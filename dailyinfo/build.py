"""정적 사이트 생성 → site/ (GitHub Pages에 그대로 배포).

검색 유입을 위해 청약 단지·청년정책·품목마다 개별 페이지를 만들고 sitemap.xml에 등록합니다.
"""
from __future__ import annotations

import html
import json
import shutil
from datetime import date
from pathlib import Path

from urllib.parse import quote

from .analyze import SIDO_ORDER, SIDO_SLUG, cy_sido, fmt_money_man

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "site"
e = html.escape

CSS = """
:root{--bg:#fff;--ink:#14161a;--mute:#5d636e;--line:#e4e6ea;--soft:#f4f5f7;--acc:#1546d8;--hot:#d6322a;--ok:#0f7b4f}
@media(prefers-color-scheme:dark){:root{--bg:#111316;--ink:#eceef1;--mute:#9aa1ad;--line:#2a2e35;--soft:#1a1d22;--acc:#7c9dff;--hot:#ff6b62;--ok:#4cc794}}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.65 "Noto Sans KR",system-ui,-apple-system,sans-serif}
a{color:var(--acc);text-decoration:none}a:hover{text-decoration:underline}
header{border-bottom:1px solid var(--line);position:sticky;top:0;background:var(--bg);z-index:5}
.top{max-width:1080px;margin:0 auto;padding:12px 16px;display:flex;gap:16px;align-items:center;flex-wrap:wrap}
.logo{font-weight:900;font-size:19px;color:var(--ink);margin-right:auto}
nav{display:flex;gap:4px;overflow-x:auto}nav a{padding:8px 12px;color:var(--ink);font-weight:500;white-space:nowrap;border-radius:8px}
nav a.on{background:var(--ink);color:var(--bg)}
main{max-width:1080px;margin:0 auto;padding:24px 16px 48px}
h1{font-size:clamp(26px,5vw,36px);line-height:1.25;margin:8px 0 8px;letter-spacing:-.02em;text-wrap:balance}
h2{font-size:21px;margin:36px 0 12px;letter-spacing:-.01em}
.lead{color:var(--mute);margin:0 0 20px}
.upd{font-size:13px;color:var(--mute)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,300px),1fr));gap:12px}
.card{border:1px solid var(--line);border-radius:12px;padding:16px;display:block;color:var(--ink);background:var(--bg)}
a.card:hover{border-color:var(--ink);text-decoration:none}
.card h3{margin:6px 0 4px;font-size:17px;line-height:1.4}
.card p{margin:0;color:var(--mute);font-size:14px}
.tag{display:inline-block;font-size:12px;font-weight:700;padding:2px 8px;border-radius:99px;background:var(--soft);color:var(--mute);margin-right:4px}
.tag.hot{background:var(--hot);color:#fff}.tag.acc{background:var(--acc);color:#fff}.tag.ok{background:var(--ok);color:#fff}
.big{font-size:26px;font-weight:900;letter-spacing:-.02em}
.down{color:var(--ok);font-weight:700}.upc{color:var(--hot);font-weight:700}
table{width:100%;border-collapse:collapse;font-size:15px;margin:8px 0 16px}
th,td{border-bottom:1px solid var(--line);padding:10px 8px;text-align:left;vertical-align:top}
th{background:var(--soft);font-weight:700;white-space:nowrap}td.n{text-align:right;white-space:nowrap}
.scroll{overflow-x:auto}
.box{background:var(--soft);border-radius:12px;padding:16px 18px;margin:16px 0}
.box ul{margin:0;padding-left:20px}.box li{margin:4px 0}
.cta{display:inline-block;background:var(--acc);color:#fff;padding:12px 18px;border-radius:10px;font-weight:700;margin:8px 8px 0 0}
.cta.alt{background:var(--ink);color:var(--bg)}
.form{display:flex;gap:8px;flex-wrap:wrap;margin:12px 0 16px}
.form label{display:flex;flex-direction:column;font-size:13px;color:var(--mute);gap:4px}
.form input,.form select{font:inherit;font-size:16px;padding:10px 12px;border:1px solid var(--line);border-radius:10px;background:var(--bg);color:var(--ink);min-height:44px}
.chart{width:100%;height:180px;display:block}
.ad{margin:24px 0;min-height:100px}
footer{border-top:1px solid var(--line);color:var(--mute);font-size:13px}
footer div{max-width:1080px;margin:0 auto;padding:24px 16px}
.disc{font-size:13px;color:var(--mute);border:1px solid var(--line);border-radius:8px;padding:10px 12px;margin:16px 0}
.subbar{position:fixed;left:0;right:0;bottom:0;display:flex;gap:8px;padding:10px 12px calc(10px + env(safe-area-inset-bottom));background:var(--bg);border-top:1px solid var(--line);z-index:9}
.sub{flex:1;text-align:center;padding:12px;border-radius:10px;font-weight:700;min-height:44px;border:0;font:inherit;font-weight:700;cursor:pointer}.sub.p{background:var(--acc);color:#fff}.sub.k{background:#fee500;color:#191919}.sub.o{flex:0 0 auto;background:#fee500;color:#191919}
.iostip{position:fixed;left:12px;right:12px;bottom:76px;background:var(--ink);color:var(--bg);padding:12px 14px;border-radius:12px;font-size:14px;z-index:10}
body:has(.subbar) footer{padding-bottom:80px}
.empty{color:var(--mute);padding:24px;text-align:center;border:1px dashed var(--line);border-radius:12px}
"""


class Site:
    def __init__(self, cfg: dict, today: date):
        self.cfg = cfg
        self.s = cfg["site"]
        self.today = today
        self.base = self.s["base_url"].rstrip("/")
        self.urls: list[str] = []

    # ------------------------------------------------------------ layout
    def page(self, path: str, title: str, desc: str, body: str, nav: str = "", affiliate: bool = False) -> None:
        ads = ""
        if self.s.get("adsense_client"):
            ads = (f'<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client='
                   f'{e(self.s["adsense_client"])}" crossorigin="anonymous"></script>')
        canon = f"{self.base}/{path}".replace("/index.html", "/")
        verify = ""
        if path == "index.html":
            if self.s.get("google_verification"):
                verify += f'<meta name="google-site-verification" content="{e(self.s["google_verification"])}">'
            if self.s.get("naver_verification"):
                verify += f'<meta name="naver-site-verification" content="{e(self.s["naver_verification"])}">'
        kurl = (self.cfg.get("kakao") or {}).get("channel_url", "")
        ocurl = (self.cfg.get("openchat") or {}).get("url", "")
        app_id = (self.cfg.get("webpush") or {}).get("onesignal_app_id", "")
        region = path.split("/")[1] if path.startswith("region/") and path.count("/") >= 2 else ""
        btns = (f'<button class="sub p" id="pushBtn" data-region="{e(region)}">🔔 매일 아침 알림 받기</button>' if app_id else "") + \
               (f'<a class="sub k" href="{e(kurl)}">💬 카톡 친구추가</a>' if kurl else "") + \
               (f'<a class="sub o" href="{e(ocurl)}">오픈채팅</a>' if ocurl and not kurl else "")
        kakao = (f'<div class="subbar">{btns}</div><div id="iosTip" class="iostip" hidden>아이폰은 아래 <b>공유</b> 버튼 → <b>홈 화면에 추가</b> → 홈 화면 아이콘으로 열고 다시 눌러주세요</div>' if btns else "")
        push_js = ""
        if app_id:
            scope = "/" + "/".join(self.base.split("/")[3:]).strip("/") + "/" if len(self.base.split("/")) > 3 else "/"
            scope = scope.replace("//", "/")
            push_js = f"""<script src="https://cdn.onesignal.com/sdks/web/v16/OneSignalSDK.page.js" defer></script>
<script>window.OneSignalDeferred=window.OneSignalDeferred||[];OneSignalDeferred.push(async function(OS){{await OS.init({{appId:"{e(app_id)}",serviceWorkerPath:"{scope.lstrip('/')}OneSignalSDKWorker.js",serviceWorkerParam:{{scope:"{scope}"}}}});}});
{{const b=document.getElementById('pushBtn');if(b){{const ios=/iPhone|iPad/.test(navigator.userAgent),standalone=navigator.standalone||matchMedia('(display-mode: standalone)').matches;
b.addEventListener('click',()=>{{if(ios&&!standalone){{document.getElementById('iosTip').hidden=false;return}}
let r=b.dataset.region;try{{r=r||localStorage.getItem('myRegionSlug')||'national';if(b.dataset.region)localStorage.setItem('myRegionSlug',b.dataset.region)}}catch(e){{r=r||'national'}}
OneSignalDeferred.push(async function(OS){{await OS.Notifications.requestPermission();if(OS.Notifications.permission){{await OS.User.addTag('region',r);b.textContent='✅ 알림 신청 완료'}}}})}})}}}}</script>"""
        kakao += push_js
        disc = f'<p class="disc">{e(self.s["coupang_disclosure"])}</p>' if affiliate else ""
        depth = path.count("/")
        rel = "../" * depth
        links = [("index.html", "홈", "home"), ("region/index.html", "우리 지역", "region"), ("cheongyak/index.html", "청약", "cy"),
                 ("youth/index.html", "청년지원금", "youth"), ("prices/index.html", "최저가", "price")]
        navhtml = "".join(f'<a href="{rel}{h}" class="{"on" if k == nav else ""}">{t}</a>' for h, t, k in links)
        doc = f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)} | {e(self.s["name"])}</title><meta name="description" content="{e(desc[:155])}">
<link rel="canonical" href="{e(canon)}">{verify}<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc[:155])}"><meta property="og:type" content="website">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="manifest" href="{rel}manifest.webmanifest"><meta name="apple-mobile-web-app-capable" content="yes"><meta name="theme-color" content="#1546d8">
<link href="https://fonts.googleapis.com/css2?family=Noto+Sans+KR:wght@400;500;700;900&display=swap" rel="stylesheet">
<style>{CSS}</style>{ads}</head><body>
<header><div class="top"><a class="logo" href="{rel}index.html">{e(self.s["name"])}</a><nav>{navhtml}</nav></div></header>
<main>{body}{disc}{kakao}</main>
<footer><div>매일 아침 공공데이터로 자동 갱신 · 마지막 갱신 {self.today:%Y년 %m월 %d일}<br>
출처: 한국부동산원 청약홈, 한국고용정보원 온통청년, 행정안전부 공공서비스(혜택) 정보, 네이버 쇼핑(가격은 조회 시점 기준이며 판매처에서 바뀔 수 있음).
신청·계약 전에는 반드시 공식 공고문을 확인하세요.</div></footer></body></html>"""
        f = OUT / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(doc, encoding="utf-8")
        self.urls.append(canon)

    def ad(self) -> str:
        return '<div class="ad"></div>' if self.s.get("adsense_client") else ""

    # ------------------------------------------------------------ 카드
    @staticmethod
    def cy_card(c: dict, rel: str = "") -> str:
        st = {"접수중": "hot", "접수예정": "acc", "마감": ""}[c["status"]]
        dd = f"D-{c['dday']}" if c["dday"] > 0 else ("오늘 시작" if c["dday"] == 0 else c["status"])
        price = (f"{fmt_money_man(c['price_min'])} ~ {fmt_money_man(c['price_max'])}" if c["price_max"] else "분양가 공고 확인")
        return (f'<a class="card" href="{rel}cheongyak/{e(c["id"])}.html"><span class="tag {st}">{e(c["status"])}</span>'
                f'<span class="tag">{e(dd)}</span><span class="tag">{e(c["region"])}</span>'
                f'<h3>{e(c["name"])}</h3><p>접수 {e(c["start"][5:].replace("-", "/"))} · {c["total"]:,}세대 · {e(price)}</p></a>')

    @staticmethod
    def youth_card(p: dict, rel: str = "") -> str:
        st = {"마감임박": "hot", "신청중": "acc", "예정": "", "상시": "ok"}[p["status"]]
        left = f"D-{p['dleft']}" if p["dleft"] is not None else p["status"]
        return (f'<a class="card" href="{rel}youth/{e(p["id"])}.html"><span class="tag {st}">{e(p["status"])}</span>'
                f'<span class="tag">{e(left)}</span><span class="tag">{e(p["category"])}</span>'
                f'<h3>{e(p["name"])}</h3><p>만 {p["min_age"]}~{p["max_age"]}세 · {e(", ".join(p["regions"][:3]))}</p></a>')

    @staticmethod
    def price_card(it: dict, rel: str = "") -> str:
        sg = it.get("signal") or {}
        if not sg:
            return ""
        cls = {"역대 최저가": "hot", "지금 사기 좋음": "ok", "평소보다 비쌈": "", "평소 수준": "", "기록 시작": "acc"}.get(sg.get("verdict"), "")
        pct = sg.get("vs_avg_pct")
        diff = (f'<span class="{"down" if pct < 0 else "upc"}">평소 대비 {pct:+.1f}%</span>' if pct is not None else "기록 중")
        return (f'<a class="card" href="{rel}prices/{e(it["id"])}.html"><span class="tag {cls}">{e(sg.get("verdict", ""))}</span>'
                f'<span class="tag">{e(it["category"])}</span><h3>{e(it["name"])}</h3>'
                f'<div class="big">{sg["price"]:,}원</div><p>{diff}</p></a>')

    @staticmethod
    def benefit_card(b: dict, rel: str = "") -> str:
        st = {"마감임박": "hot", "신청중": "acc", "상시": "ok"}[b["status"]]
        left = f"D-{b['dleft']}" if b["dleft"] is not None else "상시"
        new = '<span class="tag acc">NEW</span>' if b["new"] else ""
        return (f'<a class="card" href="{rel}benefit/{e(b["id"])}.html"><span class="tag {st}">{e(b["status"])}</span>'
                f'<span class="tag">{e(left)}</span>{new}<span class="tag">{e(b["field"])}</span>'
                f'<h3>{e(b["name"])}</h3><p>{e(b["agency"])} · {e(b["purpose"][:50])}</p></a>')

    REGION_JS = """<script>{const K='myRegion';document.querySelectorAll('[data-region]').forEach(a=>a.addEventListener('click',()=>{try{localStorage.setItem(K,a.dataset.region)}catch(e){}}));
try{const r=localStorage.getItem(K),b=document.getElementById('mine');if(r&&b){const a=document.querySelector(`[data-region="${r}"]`);if(a){b.innerHTML=`<a class="cta" href="${a.getAttribute('href')}">내 지역(${a.textContent}) 돈정보 바로가기 →</a>`}}}catch(e){}}</script>"""

    def region_picker(self, rel: str, counts: dict) -> str:
        chips = "".join(f'<a class="card" style="text-align:center;padding:12px" data-region="{s}" href="{rel}region/{SIDO_SLUG[s]}/index.html">'
                        f'<b>{s}</b><p>{counts.get(s, 0)}개</p></a>' for s in SIDO_ORDER)
        return f'<div id="mine"></div><div class="grid" style="grid-template-columns:repeat(auto-fill,minmax(88px,1fr))">{chips}</div>'

    def regions(self, cy: list[dict], yp: list[dict], bn: list[dict], items: list[dict]) -> None:
        counts = {s: sum(1 for b in bn if b["sido"] == s) for s in SIDO_ORDER}
        body = f"""<h1>우리 지역 돈정보</h1>
<p class="lead">사는 곳을 고르면 그 지역 청약, 청년지원금, 시·구·군 지원 혜택을 한곳에 모아 보여드려요. 한 번 고르면 다음부터 바로가기가 떠요.</p>
{self.region_picker("../", counts)}{self.REGION_JS}"""
        self.page("region/index.html", "지역별 지원금·청약·혜택 모아보기",
                  "서울·부산·경기 등 17개 시도와 시·군·구별 지원금, 청약 일정, 청년정책을 매일 정리합니다.", body, "region")
        nat_deals = sorted([i for i in items if (i.get("signal") or {}).get("vs_avg_pct") is not None],
                           key=lambda i: i["signal"]["vs_avg_pct"])[:3]
        for sido in SIDO_ORDER:
            slug = SIDO_SLUG[sido]
            r_cy = [c for c in cy if cy_sido(c) == sido and c["status"] != "마감"]
            r_y = [p for p in yp if sido in p["regions"]]
            r_b = [b for b in bn if b["sido"] == sido]
            sggs = sorted({b["sgg"] for b in r_b if b["sgg"]})
            hot = [b for b in r_b if b["status"] == "마감임박"][:6]
            new = [b for b in r_b if b["new"]][:6]
            city = [b for b in r_b if not b["sgg"]][:9]
            sgg_links = "".join(
                f'<a class="tag" style="padding:8px 12px;margin:4px 4px 0 0;font-size:14px" href="{quote(g)}.html">{e(g)} '
                f'{sum(1 for b in r_b if b["sgg"] == g)}</a>' for g in sggs)
            rel = "../../"
            body = f"""<p class="upd"><a href="../index.html">우리 지역</a> › {sido} · {self.today:%m월 %d일} 아침 업데이트</p>
<h1>{sido} 돈정보 — 오늘 챙길 지원금·청약</h1>
<p class="lead">{sido} 청약 {len(r_cy)}곳, 청년정책 {len(r_y)}개, {sido} 시·구·군 지원 혜택 {len(r_b)}개를 매일 정리해요.</p>
{f'<h2>⏰ {sido} 마감 임박 혜택</h2><div class="grid">{"".join(self.benefit_card(b, rel) for b in hot)}</div>' if hot else ''}
{f'<h2>🆕 {sido} 새로 생긴 혜택</h2><div class="grid">{"".join(self.benefit_card(b, rel) for b in new)}</div>' if new else ''}
<h2>🏠 {sido} 청약 일정</h2><div class="grid">{"".join(self.cy_card(c, rel) for c in r_cy[:6]) or f'<p class="empty">지금 {sido}에 접수 중인 청약이 없어요</p>'}</div>
{self.ad()}
<h2>🎓 {sido} 청년이 받을 수 있는 정책</h2><div class="grid">{"".join(self.youth_card(p, rel) for p in r_y[:6]) or '<p class="empty">해당 정책이 없어요</p>'}</div>
<p><a class="cta" href="{rel}youth/index.html">내 나이로 더 찾아보기</a></p>
<h2>🏛 {sido}시·도 지원 혜택</h2><div class="grid">{"".join(self.benefit_card(b, rel) for b in city) or '<p class="empty">정보가 없어요</p>'}</div>
{f'<h2>📍 구·군·시별 혜택</h2><p>{sgg_links}</p>' if sggs else ''}
<h2>💸 전국 공통 오늘의 최저가</h2><div class="grid">{"".join(self.price_card(i, rel) for i in nat_deals)}</div>"""
            self.page(f"region/{slug}/index.html", f"{sido} 지원금·청약·청년정책 총정리 (매일 갱신)",
                      f"{sido} 시·구·군 지원금, {sido} 청약 일정, {sido} 청년 지원 정책을 매일 아침 정리합니다. 마감 임박·신규 혜택 우선.",
                      body, "region", affiliate=bool(nat_deals))
            for g in sggs:
                g_b = [b for b in r_b if b["sgg"] == g]
                fields = sorted({b["field"] for b in g_b})
                opts = "".join(f"<option>{e(f)}</option>" for f in fields)
                body = f"""<p class="upd"><a href="../index.html">우리 지역</a> › <a href="index.html">{sido}</a> › {e(g)}</p>
<h1>{sido} {e(g)} 지원금·혜택 {len(g_b)}개 총정리</h1>
<p class="lead">{e(g)}청에서 운영하는 지원 혜택을 마감 임박 순으로 모았어요. {sido} 전체·중앙정부 혜택은 <a href="index.html">{sido} 페이지</a>에서 볼 수 있어요.</p>
<div class="form"><label>분야<select id="f"><option value="">전체</option>{opts}</select></label></div>
<div class="grid" id="g">{"".join(self.benefit_card(b, rel).replace('<a class="card"', f'<a class="card" data-f="{e(b["field"])}"', 1) for b in g_b)}</div>{self.ad()}
<script>{{const s=document.getElementById('f');s.addEventListener('change',()=>{{for(const c of document.querySelectorAll('#g .card'))c.style.display=!s.value||c.dataset.f===s.value?'':'none'}})}}</script>"""
                self.page(f"region/{slug}/{g}.html", f"{sido} {g} 지원금·혜택 총정리",
                          f"{sido} {g} 주민이 받을 수 있는 지원금과 혜택 {len(g_b)}개. 지원 대상, 내용, 신청 방법과 기한을 정리했습니다.",
                          body, "region")

    def benefits(self, bn: list[dict]) -> None:
        def para(t):
            return "".join(f"<p>{e(x.strip())}</p>" for x in str(t).split("\n") if x.strip()) or "<p>공식 안내를 확인하세요.</p>"
        for b in bn:
            where = (f'<a href="../region/{SIDO_SLUG[b["sido"]]}/{quote(b["sgg"])}.html">{e(b["sido"])} {e(b["sgg"])}</a>' if b["sgg"]
                     else f'<a href="../region/{SIDO_SLUG[b["sido"]]}/index.html">{e(b["sido"])}</a>' if b["sido"] else "전국")
            when = f"D-{b['dleft']} ({b['deadline']})" if b["dleft"] is not None else b["deadline"]
            body = f"""<p class="upd">{where} › {e(b["field"])}</p>
<h1>{e(b["name"])} — 대상·지원내용·신청방법</h1>
<p class="lead">{e(b["agency"])}{(" " + e(b["dept"])) if b["dept"] else ""} · {e(b["kind"])}</p>
<div class="box"><strong>한눈에 보기</strong><ul><li>신청 기한: <b>{e(when)}</b></li>
<li>지역: {where}</li><li>분야: {e(b["field"])}{(" · 대상 구분: " + e(b["user"])) if b["user"] else ""}</li>
{f'<li>문의: {e(b["phone"])}</li>' if b["phone"] else ''}</ul></div>
{f'<p>{e(b["purpose"])}</p>' if b["purpose"] else ''}
<h2>누가 받을 수 있나요</h2>{para(b["target"])}
{f'<h2>선정 기준</h2>{para(b["criteria"])}' if b["criteria"] else ''}
<h2>무엇을 지원하나요</h2>{para(b["content"])}{self.ad()}
<h2>어떻게 신청하나요</h2>{para(b["how"])}
<p>{f'<a class="cta" href="{e(b["url"])}">정부24에서 자세히 보기·신청</a>' if b["url"] else ''}</p>"""
            loc = f"{b['sido']} {b['sgg']}".strip() or "전국"
            self.page(f"benefit/{b['id']}.html", f"{b['name']} ({loc}) 신청 대상·방법",
                      f"{b['name']}: {b['purpose'][:60]} 신청기한 {b['deadline']}. 지원 대상과 내용, 신청 방법 정리.", body, "region")

    # ------------------------------------------------------------ 페이지들
    def home(self, cy: list[dict], yp: list[dict], items: list[dict]) -> None:
        cy_open = [c for c in cy if c["status"] != "마감"][:6]
        y_hot = [p for p in yp if p["status"] in ("마감임박", "신청중")][:6]
        deals = sorted([i for i in items if i.get("signal", {}).get("vs_avg_pct") is not None],
                       key=lambda i: i["signal"]["vs_avg_pct"])[:6]
        n_cy_now = sum(c["status"] == "접수중" for c in cy)
        n_y_hot = sum(p["status"] == "마감임박" for p in yp)
        body = f"""<p class="upd">{self.today:%Y년 %m월 %d일} 아침 업데이트</p>
<h1>오늘 챙길 돈 정보</h1>
<p class="lead">지금 접수 중인 청약 {n_cy_now}곳, 마감 임박 청년지원금 {n_y_hot}개, 평소보다 싼 생활용품을 매일 정리해요.</p>
<h2>우리 지역 돈정보 보기</h2>{self.region_picker("", self._counts)}{self.REGION_JS}
<h2>지금 접수 중·곧 시작하는 청약</h2><div class="grid">{''.join(self.cy_card(c) for c in cy_open) or '<p class="empty">진행 중인 청약이 없어요</p>'}</div>
<p><a href="cheongyak/index.html">청약 전체 보기 →</a></p>{self.ad()}
<h2>마감 임박 청년지원금</h2><div class="grid">{''.join(self.youth_card(p) for p in y_hot) or '<p class="empty">마감 임박 정책이 없어요</p>'}</div>
<p><a class="cta" href="youth/index.html">내 나이·지역으로 받을 수 있는 지원금 찾기</a></p>
<h2>오늘 평소보다 싼 것</h2><div class="grid">{''.join(self.price_card(i) for i in deals) or '<p class="empty">가격 기록을 모으는 중이에요</p>'}</div>
<p><a href="prices/index.html">최저가 전체 보기 →</a></p>"""
        self.page("index.html", "오늘 챙길 청약·청년지원금·최저가",
                  self.s["description"], body, "home", affiliate=bool(deals))

    def cheongyak(self, cy: list[dict]) -> None:
        keep = self.cfg.get("cheongyak", {}).get("keep_days_after_close", 7)
        visible = [c for c in cy if c["status"] != "마감" or
                   (c["end"] and (self.today - date.fromisoformat(c["end"])).days <= keep)]
        regions = sorted({c["region"] for c in visible if c["region"]})
        rows = "".join(
            f'<tr data-r="{e(c["region"])}"><td><span class="tag {"hot" if c["status"] == "접수중" else ""}">{e(c["status"])}</span></td>'
            f'<td><a href="{e(c["id"])}.html">{e(c["name"])}</a><br><small>{e(c["region"])} · {c["total"]:,}세대</small></td>'
            f'<td class="n">{e(c["special_start"][5:] or "-")}</td><td class="n">{e(c["first_rank"][5:] or c["start"][5:])}</td>'
            f'<td class="n">{e(fmt_money_man(c["price_min"]))}~</td></tr>' for c in visible)
        opts = "".join(f"<option>{e(r)}</option>" for r in regions)
        body = f"""<h1>청약 일정 한눈에 보기</h1>
<p class="lead">청약홈 공고를 매일 아침 모아 접수일·분양가·규제 여부를 정리했어요. 단지를 누르면 분석을 볼 수 있어요.</p>
<div class="form"><label>지역<select id="rg"><option value="">전체</option>{opts}</select></label></div>
<div class="scroll"><table id="t"><thead><tr><th>상태</th><th>단지</th><th>특별공급</th><th>1순위</th><th>분양가</th></tr></thead>
<tbody>{rows or '<tr><td colspan="5">공고가 없어요</td></tr>'}</tbody></table></div>{self.ad()}
<script>{{const s=document.getElementById('rg');s.addEventListener('change',()=>{{for(const r of document.querySelectorAll('#t tbody tr'))r.style.display=!s.value||r.dataset.r===s.value?'':'none'}})}}</script>"""
        self.page("cheongyak/index.html", "청약 일정 총정리 (매일 갱신)",
                  "전국 아파트 청약 접수 일정, 특별공급·1순위 날짜, 분양가와 규제지역 여부를 매일 정리합니다.", body, "cy")
        for c in cy:
            self.cheongyak_detail(c)

    def cheongyak_detail(self, c: dict) -> None:
        sched = [("모집공고", c["announce"]), ("특별공급 접수", c["special_start"]), ("1순위 접수", c["first_rank"]),
                 ("접수 마감", c["end"]), ("당첨자 발표", c["winner"]), ("계약", c["contract"]), ("입주 예정", c["move_in"])]
        srows = "".join(f"<tr><th>{k}</th><td>{e(v)}</td></tr>" for k, v in sched if v)
        trows = "".join(f'<tr><td>{e(t["type"])}</td><td class="n">{t["area"]}㎡</td><td class="n">{t["households"]:,}</td>'
                        f'<td class="n">{e(fmt_money_man(t["price_man"]))}</td><td class="n">{t["per_pyeong_man"]:,}만원</td></tr>'
                        for t in c["types"])
        flags = [n for k, n in (("speculative", "투기과열지구"), ("adjusted", "조정대상지역"), ("price_cap", "분양가상한제")) if c["flags"][k]]
        price_line = (f"분양가는 최고가 기준 {fmt_money_man(c['price_min'])}~{fmt_money_man(c['price_max'])}, "
                      f"3.3㎡당 평균 약 {c['ppy_avg']:,}만원이에요." if c["price_max"] else "분양가는 공고문에서 확인하세요.")
        body = f"""<p class="upd"><a href="index.html">청약</a> › {e(c["region"])}</p>
<h1>{e(c["name"])} 청약 일정·분양가 정리</h1>
<p class="lead">{e(c["address"])} · 총 {c["total"]:,}세대 · {e(" · ".join(flags) or "비규제지역")}</p>
<div class="box"><strong>한눈에 보기</strong><ul>
<li>상태: <b>{e(c["status"])}</b>{f" (접수 시작까지 D-{c['dday']})" if c["dday"] > 0 else ""}</li>
<li>{e(price_line)}</li>
{"".join(f"<li>{e(p)}</li>" for p in c["points"])}</ul></div>
<h2>청약 일정</h2><table>{srows}</table>
{f'<h2>주택형별 분양가</h2><div class="scroll"><table><thead><tr><th>주택형</th><th>공급면적</th><th>세대수</th><th>분양가(최고)</th><th>3.3㎡당</th></tr></thead><tbody>{trows}</tbody></table></div>' if trows else ''}
{self.ad()}
<h2>신청 전 체크리스트</h2><div class="box"><ul>
<li>청약통장 가입기간·예치금이 이 지역 1순위 기준을 넘는지</li>
<li>특별공급 대상(신혼부부·생애최초·다자녀·노부모)인지 — 해당되면 특별공급부터</li>
<li>전매제한·실거주 의무·재당첨 제한 기간 (공고문 확인)</li>
<li>계약금(보통 분양가의 10~20%)과 중도금 대출 가능 여부</li></ul></div>
<p>{f'<a class="cta" href="{e(c["url"])}">청약홈 공고문 보기</a>' if c["url"] else ''}{f'<a class="cta alt" href="{e(c["homepage"])}">분양 홈페이지</a>' if c["homepage"] else ''}</p>"""
        desc = f"{c['name']} 청약 접수일({c['start']}), 특별공급·1순위 일정, 주택형별 분양가와 3.3㎡당 가격, 규제 여부를 정리했습니다."
        self.page(f"cheongyak/{c['id']}.html", f"{c['name']} 청약 일정·분양가", desc, body, "cy")

    def youth(self, yp: list[dict]) -> None:
        compact = [{"i": p["id"], "n": p["name"], "c": p["category"], "a": p["min_age"], "b": p["max_age"],
                    "r": p["regions"], "s": p["status"], "d": p["dleft"]} for p in yp]
        cats = sorted({p["category"] for p in yp})
        sido_opts = "".join(f"<option>{s}</option>" for s in SIDO_ORDER)
        cat_opts = "".join(f"<option>{e(c)}</option>" for c in cats)
        data = json.dumps(compact, ensure_ascii=False).replace("</", "<\\/")
        body = f"""<h1>내가 받을 수 있는 청년지원금 찾기</h1>
<p class="lead">나이와 사는 곳만 넣으면 지금 신청할 수 있는 정책을 마감 임박 순으로 보여드려요. 온통청년 데이터를 매일 아침 갱신해요.</p>
<div class="form">
<label>만 나이<input id="age" type="number" inputmode="numeric" min="15" max="45" placeholder="예: 27"></label>
<label>사는 곳<select id="sido"><option value="">전체</option>{sido_opts}</select></label>
<label>분야<select id="cat"><option value="">전체</option>{cat_opts}</select></label></div>
<p id="cnt" class="upd"></p><div class="grid" id="list"></div>{self.ad()}
<p class="disc">소득·재직·거주기간 같은 세부 조건은 정책마다 달라요. 각 정책 페이지에서 조건을 확인하고 공식 사이트에서 신청하세요.</p>
<script>{{
const D={data};
const tag={{"마감임박":"hot","신청중":"acc","예정":"","상시":"ok"}};
const esc=s=>String(s).replace(/[&<>"]/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}}[c]));
const age=document.getElementById('age'),sido=document.getElementById('sido'),cat=document.getElementById('cat');
function draw(){{
  const a=parseInt(age.value),s=sido.value,c=cat.value;
  const r=D.filter(p=>(!a||(a>=p.a&&a<=p.b))&&(!s||p.r.includes('전국')||p.r.includes(s))&&(!c||p.c===c));
  document.getElementById('cnt').textContent=r.length+'개 정책';
  document.getElementById('list').innerHTML=r.slice(0,120).map(p=>`<a class="card" href="${{esc(p.i)}}.html"><span class="tag ${{tag[p.s]}}">${{esc(p.s)}}</span>${{p.d!==null?`<span class="tag">D-${{p.d}}</span>`:''}}<span class="tag">${{esc(p.c)}}</span><h3>${{esc(p.n)}}</h3><p>만 ${{p.a}}~${{p.b}}세 · ${{esc(p.r.slice(0,3).join(', '))}}</p></a>`).join('')||'<p class="empty">조건에 맞는 정책이 없어요</p>';
  try{{localStorage.setItem('yf',JSON.stringify([age.value,s,c]))}}catch(e){{}}
}}
try{{const v=JSON.parse(localStorage.getItem('yf')||'[]');if(v.length){{age.value=v[0];sido.value=v[1];cat.value=v[2]}}}}catch(e){{}}
[age,sido,cat].forEach(x=>x.addEventListener('input',draw));draw();
}}</script>"""
        self.page("youth/index.html", "내 나이·지역 청년지원금 찾기 (매일 갱신)",
                  "만 나이와 거주 지역을 입력하면 지금 신청 가능한 청년 지원금·정책을 마감 임박 순으로 보여줍니다.", body, "youth")
        for p in yp:
            self.youth_detail(p)

    def youth_detail(self, p: dict) -> None:
        def para(t):
            return "".join(f"<p>{e(x.strip())}</p>" for x in t.split("\n") if x.strip()) or "<p>공식 안내를 확인하세요.</p>"
        when = f"D-{p['dleft']} ({p['apply_end']} 마감)" if p["dleft"] is not None else p["apply_text"]
        body = f"""<p class="upd"><a href="index.html">청년지원금</a> › {e(p["category"])}</p>
<h1>{e(p["name"])} 신청 조건·방법</h1>
<p class="lead">{e(p["agency"])} · {e(", ".join(p["regions"]))}</p>
<div class="box"><strong>한눈에 보기</strong><ul>
<li>대상 나이: 만 {p["min_age"]}~{p["max_age"]}세</li><li>지역: {e(", ".join(p["regions"]))}</li>
<li>신청 기간: <b>{e(when)}</b></li><li>분야: {e(p["category"])}{(" · " + e(p["subcategory"])) if p["subcategory"] else ""}</li></ul></div>
<h2>어떤 정책인가요</h2>{para(p["summary"])}
<h2>무엇을 지원하나요</h2>{para(p["support"])}{self.ad()}
{f'<h2>소득·추가 조건</h2>{para(p["income"] + chr(10) + p["extra"])}' if (p["income"] or p["extra"]) else ''}
<h2>신청 방법</h2>{para(p["how"])}
<p>{f'<a class="cta" href="{e(p["url"])}">공식 신청 페이지</a>' if p["url"] else ''}<a class="cta alt" href="index.html">나에게 맞는 다른 지원금 찾기</a></p>"""
        desc = f"{p['name']}: 만 {p['min_age']}~{p['max_age']}세, {', '.join(p['regions'][:3])}. 지원 내용, 신청 기간({p['apply_text']}), 신청 방법 정리."
        self.page(f"youth/{p['id']}.html", f"{p['name']} 신청 조건·기간", desc, body, "youth")

    @staticmethod
    def chart(history: list[dict]) -> str:
        pts = history[-90:]
        if len(pts) < 2:
            return '<p class="empty">가격 기록이 쌓이면 그래프가 나타나요</p>'
        W, H, P = 600, 180, 24
        ps = [h["price"] for h in pts]
        lo, hi = min(ps), max(ps)
        span = (hi - lo) or 1
        xy = [(P + i * (W - 2 * P) / (len(ps) - 1), H - P - (v - lo) / span * (H - 2 * P)) for i, v in enumerate(ps)]
        line = " ".join(f"{x:.1f},{y:.1f}" for x, y in xy)
        lx, ly = xy[-1]
        return (f'<svg class="chart" viewBox="0 0 {W} {H}" preserveAspectRatio="none" role="img" aria-label="최근 {len(ps)}일 가격 추이">'
                f'<polyline points="{line}" fill="none" stroke="currentColor" stroke-width="2.5" vector-effect="non-scaling-stroke"/>'
                f'<circle cx="{lx:.1f}" cy="{ly:.1f}" r="5" fill="var(--hot)"/></svg>'
                f'<p class="upd">최근 {len(ps)}일 · 최저 {lo:,}원 · 최고 {hi:,}원</p>')

    def prices(self, items: list[dict]) -> None:
        cards = "".join(self.price_card(i, "../") for i in sorted(items, key=lambda i: i.get("signal", {}).get("vs_avg_pct", 0)))
        body = f"""<h1>생필품·가전 최저가 매일 기록</h1>
<p class="lead">매장에 가지 않아도, 매일 아침 온라인 최저가를 기록해서 지금이 싼지 비싼지 알려드려요.</p>
<div class="grid">{cards or '<p class="empty">기록을 모으는 중이에요</p>'}</div>{self.ad()}"""
        self.page("prices/index.html", "생필품·가전 최저가 추적 (매일 기록)",
                  "신라면, 햇반, 삼다수부터 가습기·로봇청소기까지 매일 최저가를 기록해 평소 대비 할인율과 역대 최저가를 알려줍니다.",
                  body, "price", affiliate=True)
        for it in items:
            sg, last = it.get("signal") or {}, (it.get("history") or [{}])[-1]
            if not sg:
                continue
            body = f"""<p class="upd"><a href="index.html">최저가</a> › {e(it["category"])}</p>
<h1>{e(it["name"])} 최저가 추이</h1>
<p class="lead">오늘({self.today:%m월 %d일}) 최저가와 최근 가격 흐름이에요.</p>
<div class="box"><span class="tag {"hot" if sg.get("verdict") == "역대 최저가" else "acc"}">{e(sg.get("verdict", ""))}</span>
<div class="big">{sg["price"]:,}원</div>
<p>{e(last.get("mall", ""))} · {e(last.get("title", ""))}</p>
{f'<p>최근 30일 평균 {sg["avg30"]:,}원 대비 <b class="{"down" if sg["vs_avg_pct"] < 0 else "upc"}">{sg["vs_avg_pct"]:+.1f}%</b> · 기록상 최저 {sg["low"]:,}원</p>' if "avg30" in sg else ''}
{f'<a class="cta" href="{e(last["link"])}" rel="nofollow">최저가 판매처 보기</a>' if last.get("link") else ''}
{f'<a class="cta alt" href="{e(it["coupang"]["url"])}" rel="sponsored nofollow">쿠팡 로켓배송 가격 보기</a>' if (it.get("coupang") or {}).get("url") else ''}</div>
<h2>가격 추이</h2>{self.chart(it.get("history") or [])}{self.ad()}
<h2>언제 사는 게 좋을까</h2><div class="box"><ul>
<li>평소 대비 -5% 이하면 '지금 사기 좋음', 기록상 최저와 같거나 낮으면 '역대 최저가'로 표시해요.</li>
<li>가격은 매일 아침 한 번 기록해요. 판매처 쿠폰·카드 할인은 반영되지 않아요.</li></ul></div>"""
            self.page(f"prices/{it['id']}.html", f"{it['name']} 최저가 추이",
                      f"{it['name']} 오늘 최저가 {sg['price']:,}원. 최근 가격 흐름과 평소 대비 할인율.", body, "price", affiliate=True)

    def finish(self) -> None:
        sm = "".join(f"<url><loc>{e(u)}</loc><lastmod>{self.today}</lastmod></url>" for u in self.urls)
        (OUT / "sitemap.xml").write_text(
            f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{sm}</urlset>',
            encoding="utf-8")
        (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {self.base}/sitemap.xml\n", encoding="utf-8")
        (OUT / ".nojekyll").write_text("", encoding="utf-8")
        (OUT / "kakao-auth.html").write_text("""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>카톡 연결</title><style>body{font:17px/1.6 system-ui,sans-serif;max-width:560px;margin:auto;padding:24px}
code{display:block;word-break:break-all;background:#fff8c5;padding:14px;border-radius:10px;font-size:16px;margin:12px 0}
input{width:100%;box-sizing:border-box;font-size:16px;padding:12px;border:1px solid #ccc;border-radius:10px;min-height:48px}
button{width:100%;min-height:52px;border:0;border-radius:12px;background:#fee500;font-size:17px;font-weight:700;margin-top:12px}</style></head><body>
<h1 style="font-size:22px">카카오 검수 알림 연결</h1><div id="o"></div>
<script>{const o=document.getElementById('o'),q=new URLSearchParams(location.search),c=q.get('code'),here=location.origin+location.pathname;
if(c){o.innerHTML='<p>✅ 거의 다 됐어요! 아래 코드를 복사해서 GitHub 앱 → Actions → <b>카톡 연결</b> → Run workflow 칸에 붙여넣으세요. <b>10분 안에</b> 해야 해요.</p><code id="c"></code><button id="b">코드 복사</button>';
document.getElementById('c').textContent=c;document.getElementById('b').onclick=()=>navigator.clipboard.writeText(c).then(()=>document.getElementById('b').textContent='복사됨 ✓')}
else{o.innerHTML='<p>카카오 디벨로퍼스의 <b>REST API 키</b>를 붙여넣고 버튼을 누르세요. 카카오 로그인 화면으로 넘어가요.</p><input id="k" placeholder="REST API 키" autocomplete="off"><button id="go">카카오로 연결 시작</button>';
document.getElementById('go').onclick=()=>{const k=document.getElementById('k').value.trim();if(!k)return;
location.href='https://kauth.kakao.com/oauth/authorize?response_type=code&scope=talk_message&client_id='+encodeURIComponent(k)+'&redirect_uri='+encodeURIComponent(here)}}}</script></body></html>""", encoding="utf-8")
        scope = "/" + "/".join(self.base.split("/")[3:]).strip("/") + "/" if len(self.base.split("/")) > 3 else "/"
        (OUT / "manifest.webmanifest").write_text(json.dumps({
            "name": self.s["name"], "short_name": self.s["name"][:12], "start_url": scope.replace("//", "/"),
            "scope": scope.replace("//", "/"), "display": "standalone", "background_color": "#ffffff", "theme_color": "#1546d8",
            "icons": [{"src": "icon.svg", "sizes": "any", "type": "image/svg+xml"}]}, ensure_ascii=False), encoding="utf-8")
        (OUT / "icon.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512"><rect width="512" height="512" rx="96" fill="#1546d8"/>'
                                      '<text x="256" y="330" font-size="260" text-anchor="middle" fill="#fff" font-family="sans-serif" font-weight="900">₩</text></svg>', encoding="utf-8")
        if (self.cfg.get("webpush") or {}).get("onesignal_app_id"):
            (OUT / "OneSignalSDKWorker.js").write_text('importScripts("https://cdn.onesignal.com/sdks/web/v16/OneSignalSDK.sw.js");\n', encoding="utf-8")


def build(cfg: dict, today: date, cy: list[dict], yp: list[dict], items: list[dict], bn: list[dict] | None = None) -> int:
    bn = bn or []
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    s = Site(cfg, today)
    s._counts = {x: sum(1 for b in bn if b["sido"] == x) for x in SIDO_ORDER}
    s.home(cy, yp, items)
    s.regions(cy, yp, bn, items)
    s.benefits(bn)
    s.cheongyak(cy)
    s.youth(yp)
    s.prices(items)
    s.finish()
    return len(s.urls)
