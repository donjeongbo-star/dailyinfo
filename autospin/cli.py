"""오토스핀 메인.

  python -m autospin.cli validate            설정 검사 (+ 누락 시크릿)
  python -m autospin.cli generate [--date]   내일(또는 지정일) 글 생성 → 승인 대기 이슈
  python -m autospin.cli publish             승인된 글 중 시간이 된 채널 발행
  python -m autospin.cli status              대기/승인 현황
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import traceback
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from . import cards, config, coupang
from .approval import LABEL_APPROVED, LABEL_REJECTED, make_queue
from .history import History
from .publishers import blogger, instagram, naver, threads, wordpress
from .writer import make_writer

QUEUE_DIR = config.ROOT / "queue"
PUBLISHERS = {"wordpress": wordpress, "blogger": blogger, "threads": threads,
              "instagram": instagram, "naver": naver}
CH_LABEL = {"wordpress": "워드프레스", "blogger": "Blogger", "threads": "쓰레드",
            "instagram": "인스타그램", "naver": "네이버"}
MAX_ATTEMPTS = 3


# ---------------------------------------------------------------- helpers
def _now(tz: ZoneInfo) -> datetime:
    fake = os.environ.get("AUTOSPIN_NOW")  # 테스트용 시간 고정
    return datetime.fromisoformat(fake).astimezone(tz) if fake else datetime.now(tz)


def _html_to_text(h: str) -> str:
    h = re.sub(r"<h[23][^>]*>(.*?)</h[23]>", r"\n\n■ \1\n", h, flags=re.S)
    h = re.sub(r"<li[^>]*>", "\n• ", h)
    h = re.sub(r"</p>|<br\s*/?>|</tr>", "\n", h)
    h = re.sub(r"<[^>]+>", "", h)
    h = html.unescape(h)
    return re.sub(r"\n{3,}", "\n\n", h).strip()


def _item_path(item_id: str) -> Path:
    return QUEUE_DIR / item_id / "item.json"


def _load_item(item_id: str) -> dict:
    return json.loads(_item_path(item_id).read_text(encoding="utf-8"))


def _save_item(item: dict) -> None:
    p = _item_path(item["id"])
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(item, ensure_ascii=False, indent=1), encoding="utf-8")


def _all_items() -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(QUEUE_DIR.glob("*/item.json"))]


def _load_seeds() -> dict[str, list[dict]]:
    p = config.ROOT / "config" / "seed_topics.yaml"
    if not p.exists():
        return {}
    import yaml
    return yaml.safe_load(p.read_text(encoding="utf-8")) or {}


def _related_links(hist: History, account_id: str, title: str, category: str) -> str:
    """같은 계정의 이미 발행된 글 중 관련 글 3개 → 내부링크 (페이지뷰·체류시간 = 애드센스 수익)."""
    from .history import similarity
    pool = []
    for p in hist.data["posts"]:
        url = next((u for c, u in (p.get("urls") or {}).items() if c in config.BLOG_CHANNELS and u), "")
        if p["account"] == account_id and p.get("status") == "published" and url:
            score = similarity(title, p["title"]) + (0.3 if p["category"] == category else 0)
            pool.append((score, p["title"], url))
    pool.sort(reverse=True)
    if not pool:
        return ""
    items = "".join(f'<li><a href="{html.escape(u)}">{html.escape(t)}</a></li>' for _, t, u in pool[:3])
    return f"<h3>함께 읽으면 좋은 글</h3><ul>{items}</ul>"


WEIGHTS = {"accuracy": 2, "compliance": 2, "usefulness": 1, "seo": 1, "readability": 1}


def _score(rv: dict) -> dict:
    """AI가 매긴 총점은 믿지 않고 항목 점수로 직접 계산 (정확성·규정 2배 가중)."""
    sc = {k: int((rv.get("scores") or {}).get(k, 0) or 0) for k in WEIGHTS}
    if any(sc.values()):
        rv["score"] = round(sum(sc[k] * w for k, w in WEIGHTS.items()) / sum(WEIGHTS.values()))
        rv["scores"] = sc
    rv.setdefault("risks", [])
    return rv


def _auto_ok(cfg: config.Config, rv: dict) -> bool:
    aa = cfg.settings.get("auto_approve") or {}
    if not aa.get("enabled") or rv.get("risks"):
        return False
    if rv["score"] < int(aa.get("min_score", 90)):
        return False
    for k, floor in (aa.get("min_each") or {}).items():
        if int((rv.get("scores") or {}).get(k, 0)) < int(floor):
            return False
    return True


def _next_topic(writer, acc, category, seeds, hist, threshold, avoid):
    for cand in seeds.get(category, []):
        if not hist.is_duplicate(cand["title"], threshold, avoid):
            return dict(cand, source="seed")
    for _ in range(3):
        for cand in writer.topics(acc, category, hist.titles(acc.id) + avoid):
            dup = hist.is_duplicate(cand["title"], threshold, avoid)
            if dup:
                print(f"  · 중복으로 버림: {cand['title']}  (≈ {dup})")
                continue
            return dict(cand, source="ai")
    raise RuntimeError(f"'{category}' 에서 새 주제를 찾지 못했습니다 (카테고리를 늘려보세요)")


FEED_PATH = config.ROOT / "data" / "content_feed.json"


def _next_data_topic(acc: config.Account, hist: History, existing: list[dict], tried: list[str]):
    """데이터 피드에서 아직 안 쓴 것 중 우선순위 최고. (topic, category, research)
    전국 계정은 최근 7일 안에 쓴 지역과 분야에 감점을 줘서 한 지역·한 분야만 연달아 나오지 않게 함."""
    if not FEED_PATH.exists():
        raise RuntimeError("data/content_feed.json 이 없습니다 — 먼저 python -m dailyinfo.main 실행")
    feed = json.loads(FEED_PATH.read_text(encoding="utf-8")).get(acc.data_region, [])
    used = {p.get("source_id") for p in hist.data["posts"] if p.get("source_id")}
    used |= {it.get("source_id") for it in existing if it.get("source_id")}
    used |= set(tried)
    recent = [p for p in hist.data["posts"] if p.get("account") == acc.id][-14:] + \
             [it for it in existing if it.get("account") == acc.id and it["status"] in ("pending", "approved")]
    recent_regions = [p.get("region") for p in recent if p.get("region")]
    recent_cats = [p.get("kind") for p in recent if p.get("kind")]

    def score(f):
        s = f.get("priority", 0)
        if acc.data_region == "전국" and f.get("region") != "전국":
            s -= 15 * recent_regions.count(f.get("region"))
        s -= 8 * recent_cats[-4:].count(f["category"])
        return s

    for f in sorted(feed, key=lambda x: -score(x)):
        if f["source_id"] in used:
            continue
        if acc.data_region == "전국":
            cat = "생활 최저가" if f["category"] == "최저가" else f["category"]
        else:
            cat = f"{acc.data_region} {f['category']}" if f["category"] != "최저가" else "생활 최저가"
        if cat not in acc.categories:
            cat = acc.categories[0]
        topic = {"title": f["title"], "keyword": f.get("keyword", ""), "intent": f.get("intent", "정보"),
                 "angle": f.get("angle", ""), "source": "data", "source_id": f["source_id"], "page": f.get("page", ""),
                 "region": f.get("region", ""), "kind": f["category"]}
        return topic, cat, f["research"]
    raise RuntimeError(f"{acc.data_region}: 새로 쓸 데이터가 없습니다 (오늘은 쉬어감)")


def owner_notify_generated(cfg: config.Config, created: list[dict], failures: int) -> None:
    """사장님 카톡(나에게 보내기)으로 검수 요청."""
    from . import kakao_me
    if not created and not failures:
        return
    auto = [it for it in created if it.get("auto_ok")]
    lines = [f"📝 오늘 글 {len(created)}개 검수 요청"]
    for it in created[:3]:
        first = min(it["schedule"].values())[11:16] if it["schedule"] else ""
        lines.append(f"· {it['title'][:28]} ({it['review']['score']}점{', 자동' if it.get('auto_ok') else ''} {first}~)")
    if auto:
        lines.append(f"🤖 {len(auto)}개는 반려 안 하면 자동 게시")
    if failures:
        lines.append(f"⚠️ 실패 {failures}건 (GitHub Actions 기록 확인)")
    lines.append("승인: 검수 페이지 → 글마다 '승인' 댓글")
    kakao_me.notify("\n".join(lines), kakao_me.site_url("review/"), "검수하기")


def _pick_category(acc: config.Account, hist: History, queued: list[dict]) -> str:
    """가장 적게 쓴 카테고리부터 (대기 중인 글 포함) → 카테고리가 고르게 돌아감."""
    counts = hist.category_counts(acc.id)
    for it in queued:
        if it["account"] == acc.id and it["status"] in ("pending", "approved"):
            counts[it["category"]] = counts.get(it["category"], 0) + 1
    return min(acc.categories, key=lambda c: (counts.get(c, 0), acc.categories.index(c)))


# ---------------------------------------------------------------- generate
def cmd_generate(cfg: config.Config, date_str: str | None, only: str | None) -> int:
    tz = ZoneInfo(cfg.settings.get("timezone", "Asia/Seoul"))
    target = (datetime.fromisoformat(date_str).date() if date_str else (_now(tz) + timedelta(days=1)).date())
    hist, queue = History(), make_queue()
    writer = make_writer(cfg.settings.get("model", "claude-sonnet-5-5"), today=_now(tz).date(),
                         provider=cfg.settings.get("provider", ""), drafts_date=str(target))
    print(f"✍ 글쓰기 AI: {type(writer).__name__} {getattr(writer, 'model', '')}")
    seeds = _load_seeds()
    threshold = float(cfg.settings.get("similarity_threshold", 0.45))
    disclosure = cfg.settings.get("coupang_disclosure", "")
    queue.ensure_labels()
    existing = _all_items()
    batch_titles = [it["title"] for it in existing if it["status"] in ("pending", "approved")]
    failures = 0
    created: list[dict] = []

    for acc in cfg.accounts:
        if only and acc.id != only:
            continue
        channels = acc.enabled_channels()
        if not channels:
            continue
        already = [it for it in existing if it["account"] == acc.id and it["date"] == str(target)]
        for k in range(len(already), acc.posts_per_day):
            item_id = f"{target}-{acc.id}-{k + 1}"
            try:
                print(f"▶ [{acc.id}] {target} #{k + 1}")
                category = None if acc.data_region else _pick_category(acc, hist, existing)
                # 1) 주제: 시드 먼저, 다 쓰면 AI가 시즌·검색의도 보고 기획. 전 계정 이력과 중복 금지
                min_chars = int(cfg.settings.get("blog_min_chars", 2500))
                q = cfg.settings.get("quality") or {}
                min_write = int(q.get("min_score", 80))
                max_rewrites = int(q.get("max_rewrites", 2))
                tried: list[str] = []
                art = review = research = topic = None
                for topic_try in range(int(q.get("max_topics", 3))):
                    if hasattr(writer, "next_topic"):
                        # Claude 예약 작업이 미리 써 둔 글: 그 주제 그대로
                        topic, category, research = writer.next_topic(acc.id, tried)
                        tried.append(topic["source_id"])
                    elif acc.data_region:
                        # 오늘의 돈정보 데이터 피드: 실제 공공데이터가 곧 리서치 (지어낼 게 없음)
                        topic, category, research = _next_data_topic(acc, hist, existing, tried)
                        tried.append(topic["source_id"])
                    else:
                        topic = _next_topic(writer, acc, category, seeds, hist, threshold, batch_titles + tried)
                        tried.append(topic["title"])
                    print(f"  · 카테고리 {category} / 주제({topic['source']}) {topic['title']}")
                    # 2) 리서치 → 원문 → 편집장 검수 → 80점 넘을 때까지 재작성(최대 N회, 최고본 유지)
                    if not acc.data_region:
                        research = writer.research(topic, category) if cfg.settings.get("research", True) else None
                    best = None
                    feedback = ""
                    for rnd in range(max_rewrites + 1):
                        cand_art = writer.article(acc, category, topic, min_chars, research, feedback=feedback)
                        cand_rv = _score(writer.review(acc, category, topic, cand_art, research))
                        print(f"  · {'초고' if rnd == 0 else f'재작성 {rnd}'} 점수 {cand_rv['score']} {cand_rv.get('scores', {})}")
                        if not best or cand_rv["score"] > best[1]["score"]:
                            best = (cand_art, cand_rv)
                        if cand_rv["score"] >= min_write:
                            break
                        feedback = cand_rv.get("feedback", "")
                    if best[1]["score"] >= min_write:
                        art, review = best
                        break
                    hist.add({"account": acc.id, "category": category, "title": best[0]["title"],
                              "date": str(target), "status": "dropped", "score": best[1]["score"],
                              "source_id": topic.get("source_id")})
                    hist.save()
                    print(f"  ✗ {best[1]['score']}점 < {min_write}점 → 폐기하고 다른 주제로")
                if not art:
                    raise RuntimeError(f"{len(tried)}개 주제 모두 {min_write}점 미달 — 오늘은 이 계정 발행 없음")

                # 3) 쿠팡 (구매·비교 의도일 때만)
                products = []
                if acc.coupang and art.get("coupang_keyword") and topic.get("intent", "구매") != "정보":
                    try:
                        products = coupang.search(art["coupang_keyword"])
                    except Exception as e:  # 쿠팡 실패해도 글은 진행
                        print(f"  · 쿠팡 검색 실패: {e}")
                blog_html = art["blog_html"] + _related_links(hist, acc.id, art["title"], category)
                if products:
                    blog_html = coupang.disclosure_top(disclosure) + blog_html + coupang.block_html(products, disclosure)
                # 4) 스핀
                spins = writer.spins(acc, art, list(channels))
                item = {
                    "id": item_id, "account": acc.id, "date": str(target), "category": category,
                    "topic": topic, "title": art["title"], "keywords": art.get("keywords", []),
                    "meta_description": art.get("meta_description", ""), "blog_html_final": blog_html,
                    "threads": spins.get("threads"), "threads_topic": spins.get("threads_topic", ""), "instagram": spins.get("instagram"),
                    "products": products, "review": review, "source_id": topic.get("source_id"),
                    "region": topic.get("region", ""), "kind": topic.get("kind", ""),
                    "sources": [f.get("source") for f in (research or {}).get("facts", []) if f.get("source")][:10],
                    "status": "pending", "published": {}, "attempts": {},
                    "schedule": {}, "created_at": _now(tz).isoformat(timespec="minutes"),
                }
                item["auto_ok"] = _auto_ok(cfg, review)
                for ch, conf in channels.items():
                    hh, mm = map(int, conf["time"].split(":"))
                    when = datetime(target.year, target.month, target.day, hh, mm, tzinfo=tz) + timedelta(hours=4 * k)
                    item["schedule"][ch] = when.isoformat(timespec="minutes")
                folder = QUEUE_DIR / item_id
                folder.mkdir(parents=True, exist_ok=True)
                (folder / "blog.html").write_text(blog_html, encoding="utf-8")
                if "naver" in channels and spins.get("naver_html"):
                    naver_txt = f"{art['title']}\n\n{_html_to_text(spins['naver_html'])}"
                    if products:
                        naver_txt += "\n\n■ 함께 보면 좋은 상품\n" + "\n".join(f"• {p['name']}\n  {p['url']}" for p in products)
                        naver_txt += f"\n\n{disclosure}"
                    (folder / "naver.txt").write_text(naver_txt, encoding="utf-8")
                slides = (spins.get("instagram") or {}).get("slides") or []
                if slides:  # 카드는 인스타가 없어도 블로그 그림·쓰레드 이미지로 씀
                    paths = cards.render(slides, acc.name, folder, "card")
                    item["cards"] = [str(p.relative_to(config.ROOT)) for p in paths]
                    item["card_types"] = [sl.get("type", "") for sl in slides]
                    bpaths = cards.render(slides, acc.name, folder, "blogimg", nav=False)  # 블로그 본문용
                    item["blog_images"] = [str(p.relative_to(config.ROOT)) for p in bpaths]
                item["blog_html_final"] = _place_images(item["blog_html_final"], item, alt=art.get("image_alt", art["title"]))
                (folder / "blog.html").write_text(item["blog_html_final"], encoding="utf-8")
                if (folder / "naver.txt").exists():
                    (folder / "naver.txt").write_text(_place_images_text((folder / "naver.txt").read_text(encoding="utf-8"), item),
                                                      encoding="utf-8")
                item["issue"] = queue.create(f"[{acc.name}] {art['title']}", _issue_body(item, acc, queue))
                _save_item(item)
                existing.append(item)
                created.append(item)
                batch_titles.append(item["title"])
                print(f"  ✓ 승인 대기 이슈 #{item['issue']} 생성")
            except Exception as e:
                failures += 1
                print(f"  ✗ 실패: {e}")
                traceback.print_exc()
    owner_notify_generated(cfg, created, failures)
    return 1 if failures else 0


IMG_MARK = re.compile(r"\[\[그림:(\w+)\]\]")


def _card_for(item: dict, kind: str) -> tuple[int, str] | None:
    types = item.get("card_types") or []
    imgs = item.get("blog_images") or item.get("cards") or []
    if kind in types and imgs:
        i = types.index(kind)
        return i, imgs[i]
    return None


def _place_images(html_text: str, item: dict, alt: str = "") -> str:
    """[[그림:종류]] → 카드 이미지. 이미지 주소는 사이트(review/img)에 공개되는 주소."""
    from . import kakao_me
    site = kakao_me.site_url("")
    used = set()

    def rep(m):
        hit = _card_for(item, m.group(1))
        if not hit or hit[0] in used:
            return ""
        used.add(hit[0])
        name = os.path.basename(hit[1])
        src = f"{site}review/img/{item['id']}_{name}" if site else hit[1]
        return (f'<figure style="margin:20px 0;text-align:center"><img src="{src}" alt="{html.escape(alt)}" '
                f'style="max-width:100%;width:480px;border-radius:12px" loading="lazy"></figure>')
    out = IMG_MARK.sub(rep, html_text)
    out = re.sub(r"<p>\s*</p>", "", out)
    return out


def _place_images_text(text: str, item: dict) -> str:
    """네이버 복사용 초안: 그림 자리에 '여기에 ○번 카드 이미지 넣기' 표시."""
    def rep(m):
        hit = _card_for(item, m.group(1))
        return f"\n[📷 여기에 카드 {hit[0] + 1}번 이미지 넣기 — 검수 페이지에서 저장]\n" if hit else ""
    return IMG_MARK.sub(rep, text)


def _issue_body(item: dict, acc: config.Account, queue) -> str:
    rows = "\n".join(f"| {CH_LABEL[c]} | {t.replace('T', ' ')[:16]} |" for c, t in sorted(item["schedule"].items(), key=lambda x: x[1]))
    preview = _html_to_text(item["blog_html_final"])[:1200]
    rv = item.get("review") or {}
    first = min(item["schedule"].values()).replace("T", " ")[:16] if item["schedule"] else ""
    if item.get("auto_ok"):
        decision = f"🤖 **자동 승인 예정** — {first}까지 아무것도 안 하면 그대로 발행됩니다. 막으려면 `반려`."
    else:
        decision = ("✋ **사람 확인 필요** — 80점은 넘었지만 자동 발행 기준(90점·항목별 최저점·확인 문장 0개)에 못 미칩니다. "
                    "`승인` 또는 `반려`.")
    scores = " · ".join(f"{k} {v}" for k, v in (rv.get("scores") or {}).items())
    risks = "\n".join(f"- ⚠️ {r}" for r in rv.get("risks", [])) or "- 없음"
    parts = [
        f"**계정** {acc.name} · **카테고리** {item['category']} · **주제출처** {item['topic'].get('source', '')} · **ID** `{item['id']}`",
        decision,
        f"### 편집장 점수 {rv.get('score', '-')}점\n{scores}\n\n**사람이 확인할 문장**\n{risks}",
        f"| 채널 | 예약(한국시간) |\n|---|---|\n{rows}",
        f"### 블로그 미리보기\n**{item['title']}**\n\n{preview}…\n\n[전체 HTML 보기]({queue.file_url('queue/' + item['id'] + '/blog.html')})",
    ]
    if item.get("threads"):
        parts.append("### 쓰레드\n" + "\n\n---\n".join(item["threads"]))
    if item.get("instagram"):
        ig = item["instagram"]
        imgs = " ".join(f"![]({queue.file_url(p, raw=True)})" for p in item.get("cards", [])[:3])
        parts.append(f"### 인스타그램\n{imgs}\n\n{ig.get('caption', '')}\n\n" + " ".join("#" + h for h in ig.get("hashtags", [])))
    if (QUEUE_DIR / item["id"] / "naver.txt").exists():
        parts.append(f"### 네이버 (수동 발행)\n[복사용 초안]({queue.file_url('queue/' + item['id'] + '/naver.txt')})")
    if item.get("products"):
        parts.append("### 쿠팡 상품\n" + "\n".join(f"- {p['name']}" for p in item["products"]))
    if item.get("sources"):
        parts.append("### 리서치 출처\n" + "\n".join(f"- {s}" for s in item["sources"]))
    parts.append("> 내용을 고치고 싶으면 `queue/" + item["id"] + "/item.json` 의 글을 수정한 뒤 승인하세요.")
    return "\n\n".join(parts)


# ---------------------------------------------------------------- publish
def cmd_publish(cfg: config.Config) -> int:
    tz = ZoneInfo(cfg.settings.get("timezone", "Asia/Seoul"))
    now = _now(tz)
    queue, hist = make_queue(), History()
    labels = {i["number"]: i["labels"] for i in queue.open_issues()}
    failures = 0
    report: list[str] = []

    for item in _all_items():
        if item["status"] in ("done", "rejected"):
            continue
        num = item.get("issue")
        if num not in labels:
            continue  # 이슈가 수동으로 닫힘
        lab = labels[num]
        if LABEL_REJECTED in lab:
            item["status"] = "rejected"
            hist.add({"account": item["account"], "category": item["category"], "title": item["title"],
                      "date": item["date"], "status": "rejected", "source_id": item.get("source_id")})
            _save_item(item)
            queue.close(num, "not_planned")
            print(f"✗ 반려: {item['title']}")
            continue
        if LABEL_APPROVED not in lab:
            first_slot = min(datetime.fromisoformat(t) for t in item["schedule"].values())
            if item.get("auto_approved"):
                pass
            elif item.get("auto_ok") and now >= first_slot:
                item["auto_approved"] = True
                queue.comment(num, f"🤖 {first_slot:%H:%M}까지 반려가 없어 자동 승인했습니다 "
                                   f"(편집장 {item.get('review', {}).get('score')}점, 확인 필요 문장 0개).")
                print(f"🤖 자동 승인: {item['title']}")
            else:
                continue
        item["status"] = "approved"
        acc = cfg.account(item["account"])
        channels = acc.enabled_channels()
        blog_ch = acc.blog_channel()
        ctx = {"blog_url": "", "image_urls": []}
        if blog_ch and blog_ch in item["published"]:
            ctx["blog_url"] = item["published"][blog_ch].get("url", "")
        if (QUEUE_DIR / item["id"] / "naver.txt").exists():
            ctx["naver_draft_url"] = queue.file_url(f"queue/{item['id']}/naver.txt")

        # 블로그 먼저 (쓰레드에 블로그 링크를 넣기 위해)
        order = sorted(item["schedule"], key=lambda c: (c != blog_ch, item["schedule"][c]))
        for ch in order:
            if ch in item["published"] or ch not in channels:
                continue
            if datetime.fromisoformat(item["schedule"][ch]) > now:
                continue
            if item["attempts"].get(ch, 0) >= MAX_ATTEMPTS:
                continue
            blog_pending = (blog_ch and ch != blog_ch and blog_ch not in item["published"]
                            and item["attempts"].get(blog_ch, 0) < MAX_ATTEMPTS)
            if blog_pending and ch in ("threads",):
                continue  # 블로그 올라간 뒤 링크 달고 발행
            try:
                if ch == "instagram":
                    ctx["image_urls"] = _image_urls(item, acc, queue)
                if ch == "threads" and item.get("cards"):
                    try:
                        ctx["threads_image"] = _image_urls(item, acc, queue)[0]  # 표지 카드
                    except Exception:
                        ctx["threads_image"] = ""
                print(f"▶ {item['id']} → {ch}")
                if os.environ.get("AUTOSPIN_DRY_RUN"):
                    res = {"id": "dry", "url": f"https://example.com/{ch}/{item['id']}"}
                    if ch == "naver":
                        res = naver.publish(acc, channels[ch], item, ctx)
                else:
                    res = PUBLISHERS[ch].publish(acc, channels[ch], item, ctx)
                res["at"] = _now(tz).isoformat(timespec="minutes")
                item["published"][ch] = res
                if ch == blog_ch:
                    ctx["blog_url"] = res.get("url", "")
                queue.comment(num, res.get("note") or f"✅ {CH_LABEL[ch]} 발행 완료: {res.get('url', '')}")
                report.append(f"✅ {CH_LABEL[ch]}: {item['title'][:20]}" + (" (네이버는 붙여넣기 필요)" if res.get("manual") else ""))
                print(f"  ✓ {res.get('url', '')}")
            except Exception as e:
                failures += 1
                item["attempts"][ch] = item["attempts"].get(ch, 0) + 1
                msg = str(e)[:1500]
                print(f"  ✗ {ch} 실패 ({item['attempts'][ch]}/{MAX_ATTEMPTS}): {msg}")
                if item["attempts"][ch] >= MAX_ATTEMPTS:
                    queue.comment(num, f"⚠️ {CH_LABEL[ch]} 발행 {MAX_ATTEMPTS}회 실패, 건너뜁니다.\n```\n{msg}\n```")
                    report.append(f"⚠️ {CH_LABEL[ch]} 실패: {item['title'][:20]}")
            _save_item(item)

        remaining = [c for c in item["schedule"] if c in channels and c not in item["published"]
                     and item["attempts"].get(c, 0) < MAX_ATTEMPTS]
        if not remaining:
            item["status"] = "done"
            hist.add({"account": item["account"], "category": item["category"], "title": item["title"],
                      "date": item["date"], "status": "published", "source_id": item.get("source_id"),
                      "region": item.get("region", ""), "kind": item.get("kind", ""),
                      "urls": {c: r.get("url", "") for c, r in item["published"].items()}})
            _save_item(item)
            queue.close(num)
            print(f"✓ 완료: {item['title']}")
        else:
            _save_item(item)
    hist.save()
    if report:
        from . import kakao_me
        kakao_me.notify("\n".join(["📤 게시 결과"] + report[:6]), kakao_me.site_url("review/"), "확인하기")
    return 1 if failures else 0


def _image_urls(item: dict, acc: config.Account, queue) -> list[str]:
    paths = [config.ROOT / p for p in item.get("cards", [])]
    if not paths:
        raise RuntimeError("카드 이미지가 없습니다")
    if os.environ.get("AUTOSPIN_DRY_RUN"):
        return [str(p) for p in paths]
    if "wordpress" in acc.enabled_channels():
        return [wordpress.upload_media(acc.enabled_channels()["wordpress"], p) for p in paths]
    base = os.environ.get("IMAGE_BASE_URL", "").rstrip("/")
    if base:
        return [f"{base}/{p.relative_to(config.ROOT).as_posix()}" for p in paths]
    from . import kakao_me  # 돈정보 사이트의 검수 페이지가 이미지를 호스팅
    site = kakao_me.site_url("")
    if site:
        return [f"{site}review/img/{item['id']}_{p.name}" for p in paths]
    raise RuntimeError("이미지 공개 주소가 없습니다 (wordpress 채널 또는 IMAGE_BASE_URL 필요)")


# ---------------------------------------------------------------- misc
def cmd_status(cfg: config.Config) -> int:
    for it in _all_items():
        if it["status"] in ("done", "rejected"):
            continue
        done = ",".join(it["published"]) or "-"
        print(f"{it['id']:28} {it['status']:9} 발행됨[{done}]  {it['title']}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="autospin")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("validate")
    g = sub.add_parser("generate")
    g.add_argument("--date", help="YYYY-MM-DD (기본: 내일)")
    g.add_argument("--account", help="이 계정만 생성")
    sub.add_parser("publish")
    sub.add_parser("status")
    args = ap.parse_args(argv)
    try:
        cfg = config.load()
    except config.ConfigError as e:
        print(f"❌ {e}")
        return 2
    if args.cmd == "validate":
        missing = config.validate(cfg, check_secrets=True)
        for a in cfg.accounts:
            print(f"✓ {a.id}: {', '.join(a.categories)} → {', '.join(a.enabled_channels())}")
        if missing:
            print("⚠️ 아직 등록 안 된 시크릿:\n  " + "\n  ".join(missing))
        print("설정 OK — 카테고리 겹침 없음")
        return 0
    if args.cmd == "generate":
        return cmd_generate(cfg, args.date, args.account)
    if args.cmd == "publish":
        return cmd_publish(cfg)
    return cmd_status(cfg)


if __name__ == "__main__":
    sys.exit(main())
