"""매일 실행: 수집 → 저장 → 분석 → 사이트 생성 → SNS 요약.

  python -m dailyinfo.main            전체 실행
  python -m dailyinfo.main --no-post  SNS 발행 없이
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import yaml

from . import analyze, build, collectors, coupang, http, notify
from .collectors import ROOT

DATA = ROOT / "data"
KST = ZoneInfo("Asia/Seoul")


def _today() -> date:
    fake = os.environ.get("DAILYINFO_TODAY")
    return date.fromisoformat(fake) if fake else datetime.now(KST).date()


def _load(name, default):
    p = DATA / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def _save(name, obj):
    p = DATA / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=0), encoding="utf-8")


def run(post: bool) -> int:
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    today = _today()
    errors = []

    # 1) 청약 — 지난 공고도 보관해 개별 페이지 유지 (검색 유입 자산)
    store = _load("cheongyak_raw.json", {"notices": {}, "models": {}})
    try:
        notices, models = collectors.fetch_cheongyak(str(today - timedelta(days=60)))
        for n in notices:
            store["notices"][str(n.get("HOUSE_MANAGE_NO"))] = n
        for m in models:
            store["models"].setdefault(str(m.get("HOUSE_MANAGE_NO")), {})[str(m.get("HOUSE_TY"))] = m
        _save("cheongyak_raw.json", store)
        print(f"✓ 청약 공고 {len(notices)}건 수집 (보관 {len(store['notices'])}건)")
    except Exception as ex:
        errors.append(f"청약 수집 실패: {ex}")
        traceback.print_exc()
    cy = analyze.cheongyak(list(store["notices"].values()),
                           [m for d in store["models"].values() for m in d.values()], today)

    # 2) 청년정책
    try:
        if not collectors.DRY and not os.environ.get("YOUTH_API_KEY"):
            raise LookupError("YOUTH_API_KEY 없음")
        raw = collectors.fetch_youth()
        _save("youth_raw.json", raw)
        print(f"✓ 청년정책 {len(raw)}건 수집")
    except LookupError:
        print("  · 청년정책: 온통청년 키 승인 전이라 건너뜀")
        raw = _load("youth_raw.json", [])
    except Exception as ex:
        errors.append(f"청년정책 수집 실패: {ex}")
        traceback.print_exc()
        raw = _load("youth_raw.json", [])
    yp = analyze.youth(raw, today, cfg.get("youth", {}).get("closing_soon_days", 7))

    # 2-1) 정부24 혜택 (중앙·시도·시군구 전체)
    try:
        braw = collectors.fetch_benefits()
        _save("benefits_raw.json", braw)
        print(f"✓ 정부24 혜택 {len(braw)}건 수집")
    except Exception as ex:
        errors.append(f"정부24 혜택 수집 실패: {ex}")
        traceback.print_exc()
        braw = _load("benefits_raw.json", [])
    bn = analyze.benefits(braw, today)

    # 3) 최저가 — 품목별 매일 1줄 기록
    items = []
    for it in cfg.get("prices", []):
        hist = _load(f"prices/{it['id']}.json", [])
        try:
            best = collectors.fetch_lowest(it)
            if best:
                hist = [h for h in hist if h["date"] != str(today)] + [dict(best, date=str(today))]
                _save(f"prices/{it['id']}.json", hist)
            else:
                print(f"  · {it['name']}: 가격 데이터 없음")
            if not collectors.DRY:
                time.sleep(0.2)
        except Exception as ex:
            errors.append(f"{it['name']} 가격 실패: {ex}")
        items.append(dict(it, history=hist, signal=analyze.price_signal(hist), coupang=_coupang_link(it, today)))
    print(f"✓ 최저가 {sum(1 for i in items if i['signal'])}/{len(items)}개 품목")

    # 3-1) AI 글쓰기용 주제 피드 (실제 데이터 = 사실 근거)
    feed = make_content_feed(cfg, today, cy, yp, bn, items)
    _save("content_feed.json", feed)
    print("✓ 글감 피드: " + ", ".join(f"{k} {len(v)}개" for k, v in feed.items()))

    # 4) 사이트
    n = build.build(cfg, today, cy, yp, items, bn)
    print(f"✓ 사이트 {n}페이지 생성")

    # 5) SNS 요약
    digest = make_digest(cfg, today, cy, yp, items)
    regional = {s: make_region_digest(cfg, today, s, cy, yp, bn) for s in analyze.SIDO_ORDER}
    digest["regions"] = {s: d for s, d in regional.items()}
    _save("digest.json", digest)
    (build.OUT / "digest").mkdir(exist_ok=True)
    (build.OUT / "digest" / "national.txt").write_text("\n\n---\n\n".join(digest["threads"]), encoding="utf-8")
    for s, d in regional.items():
        (build.OUT / "digest" / f"{analyze.SIDO_SLUG[s]}.txt").write_text("\n\n---\n\n".join(d), encoding="utf-8")
    # (쓰레드·블로그 게시는 autospin 이 AI 글 + 사장님 검수를 거쳐 처리 — 여기서 직접 올리지 않음)

    # 6) 구독자 발송 (카톡 문구 생성 + 텔레그램)
    kakao = notify.kakao_texts(cfg, today, digest)
    kdir = build.OUT / "kakao"
    kdir.mkdir(exist_ok=True)
    for fn, txt in kakao.items():
        (kdir / fn).write_text(txt, encoding="utf-8")
    write_kakao_page(kdir, kakao, today, notify.is_send_day(cfg, today),
                     analyze.SIDO_SLUG.get((cfg.get("kakao") or {}).get("my_region", ""), ""))
    print(f"✓ 카톡 문구 {len(kakao)}개 생성" + (" (오늘 발송일)" if notify.is_send_day(cfg, today) else ""))
    try:
        sent = notify.onesignal(cfg, today, digest, dry=not post)
        if sent:
            print(f"✓ 웹 푸시 예약({(cfg.get('webpush') or {}).get('send_time', '08:00')}): " + ", ".join(sent[:6]) + (" …" if len(sent) > 6 else ""))
    except Exception as ex:
        errors.append(f"웹 푸시 실패: {ex}")
    try:
        sent = notify.telegram(cfg, digest, today, kakao, dry=not post)
        if sent and (cfg.get("telegram") or {}).get("national"):
            print("✓ 텔레그램: " + ", ".join(sent))
    except Exception as ex:
        errors.append(f"텔레그램 실패: {ex}")

    if errors:
        print("⚠️ 일부 실패:\n  " + "\n  ".join(errors))
    return 1 if len(errors) >= 3 else 0  # 하나쯤 실패해도 사이트는 갱신


_COUPANG_CALLS = [0]


def _coupang_link(it: dict, today: date) -> dict | None:
    """쿠팡 파트너스 링크 (검색 API 호출 한도가 작아 7일마다 갱신, 한 번 실행에 최대 8회)."""
    cache = _load("coupang_links.json", {})
    hit = cache.get(it["id"])
    if hit and (today - date.fromisoformat(hit["date"])).days < 7:
        return hit
    if _COUPANG_CALLS[0] >= 8:
        return hit
    try:
        _COUPANG_CALLS[0] += 1
        res = coupang.search(it["query"], limit=1)
        if res:
            hit = dict(res[0], date=str(today))
            cache[it["id"]] = hit
            _save("coupang_links.json", cache)
    except Exception as ex:
        print(f"  · 쿠팡 링크 실패({it['name']}): {ex}")
    return hit


def make_content_feed(cfg, today, cy, yp, bn, items) -> dict:
    """글감 피드 (우선순위 높은 순). 각 글감의 research = 글에 쓸 수 있는 사실 전부.

    content.regions: [전국]        → 전국 글감 하나로 (중앙정부 혜택·전국 청년정책·전 지역 청약·각 지역 마감 임박 혜택)
    content.regions: [서울, 경기]  → 지역별 글감 (지역 전용 계정용)
    """
    base = cfg["site"]["base_url"].rstrip("/")
    regions = (cfg.get("content") or {}).get("regions") or ["전국"]
    asof = str(today)

    def F(text, url):
        return {"fact": text, "source": url, "as_of": asof}

    def research(facts, links, **extra):
        return {"facts": facts, "official_links": links, "outdated_warnings": [], "competitor_gaps": []} | extra

    allx = []
    for b in bn:
        where = f"{b['sido']} {b['sgg']}".strip()
        national = not b["sido"]
        named = (b["sgg"] and b["sgg"] in b["name"]) or (b["sido"] and not b["sgg"] and b["sido"] in b["name"])
        prefix = "" if national or named else where + " "
        pr = (90 if b["status"] == "마감임박" else 40) + (15 if b["new"] else 0) + min(b["views"] // 1000, 10)
        pr += 20 if national else 0  # 전국 누구나 해당 → 독자 범위가 넓음
        facts = [F(f"{k}: {v}", b["url"]) for k, v in [
            ("서비스명", b["name"]), ("운영 기관", f"{b['agency']} {b['dept']}".strip()), ("목적", b["purpose"]),
            ("지원 대상", b["target"]), ("선정 기준", b["criteria"]), ("지원 내용", b["content"]),
            ("신청 방법", b["how"]), ("신청 기한", b["deadline"]), ("문의", b["phone"])] if v]
        allx.append({"source_id": f"benefit:{b['id']}", "category": "지원금", "priority": pr, "region": b["sido"] or "전국",
                     "title": f"{prefix}{b['name']} 신청 대상·방법 정리", "keyword": f"{b['sgg'] or b['sido']} {b['name']}".strip(),
                     "intent": "정보", "angle": (f"{where} 주민이 받을 수 있는지 조건별로 정리" if not national else "누가 받을 수 있는지 조건별로 정리"),
                     "page": f"{base}/benefit/{b['id']}.html",
                     "research": research(facts, [{"name": "정부24 상세 안내", "url": b["url"]}] if b["url"] else [])})
    for c in cy:
        if c["status"] == "마감":
            continue
        pr = 95 if (c["status"] == "접수예정" and c["dday"] <= 10) else 85 if c["status"] == "접수중" else 50
        pr += 5 if c["total"] >= 1000 else 0
        types = "; ".join(f"{t['type']} {t['area']}㎡ {analyze.fmt_money_man(t['price_man'])}(3.3㎡당 {t['per_pyeong_man']:,}만원)" for t in c["types"])
        facts = [F(x, c["url"]) for x in [
            f"단지: {c['name']} / 주소: {c['address']} / 총 {c['total']:,}세대",
            f"일정: 모집공고 {c['announce']}, 특별공급 {c['special_start']}, 1순위 {c['first_rank']}, 접수 마감 {c['end']}, 당첨 발표 {c['winner']}, 계약 {c['contract']}, 입주 예정 {c['move_in']}",
            f"주택형별 최고 분양가: {types}" if types else "",
            "규제: " + (", ".join(n for k, n in (("speculative", "투기과열지구"), ("adjusted", "조정대상지역"), ("price_cap", "분양가상한제 적용")) if c["flags"][k]) or "비규제지역"),
        ] + c["points"] if x]
        allx.append({"source_id": f"cheongyak:{c['id']}", "category": "청약", "priority": pr, "region": analyze.cy_sido(c) or "전국",
                     "title": f"{c['name']} 청약 일정·분양가 분석", "keyword": f"{c['name']} 분양가",
                     "intent": "정보", "angle": "일정·분양가·규제를 한 번에, 누가 노려볼 만한지",
                     "page": f"{base}/cheongyak/{c['id']}.html",
                     "research": research(facts, [{"name": "청약홈 공고문", "url": c["url"]}] if c["url"] else [])})
    for y in yp:
        national = "전국" in y["regions"]
        pr = (85 if y["status"] == "마감임박" else 60 if y["status"] == "신청중" else 35) + (10 if national else 0)
        facts = [F(f"{k}: {v}", y["url"]) for k, v in [
            ("정책명", y["name"]), ("기관", y["agency"]), ("대상 나이", f"만 {y['min_age']}~{y['max_age']}세"),
            ("지역", ", ".join(y["regions"])), ("신청 기간", y["apply_text"]), ("정책 설명", y["summary"]),
            ("지원 내용", y["support"]), ("소득 조건", y["income"]), ("추가 자격", y["extra"]), ("신청 방법", y["how"])] if v]
        label = "" if national or any(r in y["name"] for r in y["regions"]) else f" ({', '.join(y['regions'][:2])} 청년)"
        allx.append({"source_id": f"youth:{y['id']}", "category": "청년정책", "priority": pr,
                     "region": "전국" if national else y["regions"][0],
                     "title": f"{y['name']} 신청 조건·방법{label}", "keyword": f"청년 {y['name']}",
                     "intent": "정보", "angle": "조건 체크리스트로 내가 해당되는지 바로 확인",
                     "page": f"{base}/youth/{y['id']}.html",
                     "research": research(facts, [{"name": "신청 페이지", "url": y["url"]}] if y["url"] else [])})
    deals = [i for i in items if (i.get("signal") or {}).get("vs_avg_pct") is not None and i["signal"]["vs_avg_pct"] <= -5]
    if deals and (today.weekday() == 6 or any(i["signal"].get("is_lowest") for i in deals)):
        wk = today.isocalendar()
        facts = [F(f"{i['name']}: 오늘 최저가 {i['signal']['price']:,}원, 최근 30일 평균 {i['signal']['avg30']:,}원 대비 {i['signal']['vs_avg_pct']:+.1f}%"
                   + (", 기록상 최저가" if i["signal"].get("is_lowest") else ""), f"{base}/prices/{i['id']}.html") for i in deals]
        allx.append({"source_id": f"prices:{wk[0]}-W{wk[1]}", "category": "최저가", "priority": 70, "region": "전국",
                     "title": f"이번 주 생활용품 최저가 ({today:%m월 %d일} 기준)", "keyword": "생필품 최저가",
                     "intent": "구매", "angle": "평소보다 싼 것만, 지금 사도 되는지 판단 기준", "page": f"{base}/prices/",
                     "research": research(facts, [], product_keywords=[i["query"] for i in deals[:3]],
                                          outdated_warnings=["가격은 조회 시점 기준이며 판매처에서 바뀔 수 있음"])})

    feed = {}
    for r in regions:
        if r == "전국":
            feed[r] = sorted(allx, key=lambda x: -x["priority"])
        else:
            feed[r] = sorted([x for x in allx if x["region"] == r], key=lambda x: -x["priority"])
    return feed


def write_kakao_page(kdir, kakao: dict, today: date, send_day: bool, mine: str = "") -> None:
    """관리자용 복사 페이지 (검색 노출 안 함)."""
    import html as H
    first = ["welcome.txt"] + ([f"send_{mine}.txt", f"post_{mine}.txt"] if mine else []) + ["send_national.txt", "post_national.txt"]
    order = first + sorted(f for f in kakao if f not in first)
    blocks = []
    for i, fn in enumerate(f for f in order if f in kakao):
        label = {"welcome": "웰컴 메시지 (한 번만 설정)", "send": "📣 오늘 발송문", "post": "포스트·오픈채팅방 공지"}[fn.split("_")[0].replace(".txt", "")]
        blocks.append(f'<section><h3>{label} · {H.escape(fn)}</h3><textarea id="t{i}" readonly>{H.escape(kakao[fn])}</textarea>'
                      f'<button onclick="navigator.clipboard.writeText(document.getElementById(\'t{i}\').value).then(()=>this.textContent=\'복사됨 ✓\')">복사</button></section>')
    page = f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>카톡 문구 {today}</title><style>
body{{font:16px/1.5 system-ui,sans-serif;margin:0;padding:16px;max-width:760px;margin:auto;background:#fafafa;color:#111}}
section{{background:#fff;border:1px solid #e5e5e5;border-radius:12px;padding:14px;margin:12px 0}}h3{{margin:0 0 8px;font-size:15px}}
textarea{{width:100%;height:180px;font:inherit;font-size:15px;border:1px solid #ddd;border-radius:8px;padding:10px;box-sizing:border-box}}
button{{margin-top:8px;width:100%;min-height:44px;border:0;border-radius:10px;background:#fee500;font-weight:700;font-size:16px}}</style></head><body>
<h1 style="font-size:22px">{today:%m월 %d일} 카카오 채널 문구</h1>
<p>{"📣 <b>오늘은 발송일</b> — 관리자센터 › 메시지 보내기 › 친구 그룹 지정 후 지역별 발송문을 붙여넣으세요." if send_day else "오늘은 포스트만 올리면 돼요 (무료)."}</p>
{''.join(blocks)}</body></html>"""
    (kdir / "index.html").write_text(page, encoding="utf-8")


def make_digest(cfg, today, cy, yp, items) -> dict:
    base = cfg["site"]["base_url"].rstrip("/")
    wd = "월화수목금토일"[today.weekday()]
    open_now = [c for c in cy if c["status"] == "접수중"]
    starting = [c for c in cy if c["status"] == "접수예정" and c["dday"] <= 3]
    y_hot = [p for p in yp if p["status"] == "마감임박"]
    deals = sorted([i for i in items if (i.get("signal") or {}).get("vs_avg_pct", 0) <= -5],
                   key=lambda i: i["signal"]["vs_avg_pct"])

    p1 = [f"📌 {today:%m/%d}({wd}) 오늘 챙길 돈 정보"]
    if open_now or starting:
        p1.append(f"\n🏠 청약 접수중 {len(open_now)}곳 · 3일 내 시작 {len(starting)}곳")
        for c in (open_now + starting)[:3]:
            p1.append(f"- {c['name']} ({c['region']}) {c['start'][5:].replace('-', '/')}~")
    if y_hot:
        p1.append(f"\n🎓 마감 임박 청년지원금 {len(y_hot)}개")
        for p in y_hot[:3]:
            p1.append(f"- {p['name']} D-{p['dleft']}")
    p2 = ["💸 오늘 평소보다 싼 것"]
    for i in deals[:4]:
        p2.append(f"- {i['name']} {i['signal']['price']:,}원 ({i['signal']['vs_avg_pct']:+.0f}%)"
                  + (" 🔥역대최저" if i["signal"].get("is_lowest") else ""))
    if len(p2) == 1:
        p2.append("- 오늘은 특별히 싼 품목이 없어요. 급하지 않으면 기다려도 돼요")
    p3 = [f"내 나이·지역으로 받을 수 있는 지원금 찾기, 청약 분양가 분석은 여기 👉 {base}/",
          "매일 아침 자동 업데이트돼요. 저장해두고 아침마다 확인하세요!"]
    return {"date": str(today), "threads": ["\n".join(p1), "\n".join(p2), "\n".join(p3)],
            "counts": {"cy_open": len(open_now), "youth_hot": len(y_hot), "deals": len(deals)}}


def make_region_digest(cfg, today, sido, cy, yp, bn) -> list[str]:
    base = cfg["site"]["base_url"].rstrip("/")
    wd = "월화수목금토일"[today.weekday()]
    r_cy = [c for c in cy if analyze.cy_sido(c) == sido and c["status"] != "마감"]
    r_b = [b for b in bn if b["sido"] == sido]
    hot = [b for b in r_b if b["status"] == "마감임박"]
    new = [b for b in r_b if b["new"]]
    r_y = [p for p in yp if sido in p["regions"] and "전국" not in p["regions"] and p["status"] in ("마감임박", "신청중")]
    p1 = [f"📍 {today:%m/%d}({wd}) {sido} 사람이 오늘 챙길 돈 정보"]
    if hot:
        p1.append(f"\n⏰ 마감 임박 {len(hot)}개")
        p1 += [f"- {b['name']} ({b['sgg'] or sido}) D-{b['dleft']}" for b in hot[:3]]
    if new:
        p1.append(f"\n🆕 새로 생긴 혜택 {len(new)}개")
        p1 += [f"- {b['name']} ({b['sgg'] or sido})" for b in new[:3]]
    p2 = []
    if r_cy:
        p2.append(f"🏠 {sido} 청약 {len(r_cy)}곳")
        p2 += [f"- {c['name']} {c['start'][5:].replace('-', '/')}~ ({c['status']})" for c in r_cy[:3]]
    if r_y:
        p2.append(f"\n🎓 {sido} 청년만 받는 정책")
        p2 += [f"- {p['name']}" + (f" D-{p['dleft']}" if p["dleft"] is not None else "") for p in r_y[:3]]
    if not p2:
        p2 = [f"오늘 {sido}에 새 청약·청년정책 소식은 없어요. 대신 상시 신청 가능한 혜택을 확인해보세요."]
    p3 = [f"{sido} 구·군별 지원금 전체 목록 👉 {base}/region/{analysis_slug(sido)}/",
          f"{sido} 사는 친구한테 공유해주세요!"]
    return ["\n".join(p1).strip(), "\n".join(p2).strip(), "\n".join(p3).strip()]


def analysis_slug(sido: str) -> str:
    return analyze.SIDO_SLUG[sido]


def post_threads(texts: list[str], uid: str, tok: str) -> None:
    base = "https://graph.threads.net/v1.0"
    prev = None
    for t in texts:
        params = {"media_type": "TEXT", "text": t[:500], "access_token": tok}
        if prev:
            params["reply_to_id"] = prev
        c = http.request("POST", f"{base}/{uid}/threads", params=params)
        time.sleep(3)
        prev = http.request("POST", f"{base}/{uid}/threads_publish",
                            params={"creation_id": c["id"], "access_token": tok})["id"]
        time.sleep(3)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-post", action="store_true")
    return run(post=not ap.parse_args(argv).no_post)


if __name__ == "__main__":
    sys.exit(main())
