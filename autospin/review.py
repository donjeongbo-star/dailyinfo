"""휴대폰 검수 페이지: site/review/index.html (검색 노출 안 함).

카톡 알림의 [검수하기] 버튼이 여기로 옵니다. 글마다 미리보기(블로그·쓰레드·카드뉴스·네이버)와
'승인/반려하러 가기' 버튼(GitHub 이슈, 댓글로 '승인' 또는 '반려' 입력)을 보여줍니다.
인스타 카드 이미지도 여기서 공개 주소로 호스팅됩니다.
"""
from __future__ import annotations

import html
import re
import json
import os
import shutil
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .config import ROOT

e = html.escape
QUEUE = ROOT / "queue"
OUT = ROOT / "site" / "review"
CH = {"wordpress": "워드프레스", "blogger": "Blogger", "threads": "쓰레드", "instagram": "인스타", "naver": "네이버"}


def _items() -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(QUEUE.glob("*/item.json"))]


def build() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "img").mkdir(exist_ok=True)
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    now = datetime.now(ZoneInfo("Asia/Seoul"))
    todo, done = [], []
    for it in _items():
        for rel in it.get("cards", []) + it.get("blog_images", []):  # 인스타·블로그 이미지 공개
            src = ROOT / rel
            if src.exists():
                shutil.copyfile(src, OUT / "img" / f"{it['id']}_{src.name}")
        if it["status"] in ("pending", "approved"):
            todo.append(it)
        elif it["status"] == "done" and it.get("created_at", "") >= (now - timedelta(days=3)).isoformat()[:10]:
            done.append(it)

    def card(it: dict) -> str:
        rv = it.get("review") or {}
        issue = f"https://github.com/{repo}/issues/{it['issue']}" if repo and it.get("issue") else "#"
        sched = " · ".join(f"{CH.get(c, c)} {t[11:16]}" + (" ✓" if c in it.get("published", {}) else "")
                           for c, t in sorted(it["schedule"].items(), key=lambda x: x[1]))
        badge = ('<span class="b ok">승인됨</span>' if it["status"] == "approved" or it.get("auto_approved")
                 else '<span class="b auto">자동 게시 예정</span>' if it.get("auto_ok") else '<span class="b wait">검수 필요</span>')
        risks = "".join(f"<li>{e(r)}</li>" for r in rv.get("risks", [])) or "<li>없음</li>"
        threads = "".join(f'<p class="th">{e(t)}</p>' for t in (it.get("threads") or []))
        imgs = "".join(f'<img src="img/{e(it["id"])}_{e(os.path.basename(p))}" alt="">' for p in it.get("cards", []))
        ig = it.get("instagram") or {}
        naver = ""
        nf = QUEUE / it["id"] / "naver.txt"
        bimgs = [f"img/{it['id']}_{os.path.basename(p)}" for p in (it.get("blog_images") or it.get("cards") or [])]
        if nf.exists():
            ntxt = nf.read_text(encoding="utf-8")
            naver = (f'<details><summary>네이버 블로그 (폰으로 올리기)</summary>'
                     f'<ol class="steps"><li><button class="btn" data-imgs="{e(json.dumps(bimgs))}" data-name="{e(it["id"])}">① 그림 {len(bimgs)}장 사진첩에 저장</button></li>'
                     f'<li><button class="btn" data-copy="nv-{e(it["id"])}">② 네이버용 글 복사</button></li>'
                     f'<li><a class="btn alt" href="https://m.blog.naver.com">③ 네이버 블로그 열기</a><br><small>글쓰기 → 붙여넣기 → 📷 표시 자리에 저장한 그림 넣기 → 발행</small></li></ol>'
                     f'<pre id="nv-{e(it["id"])}">{e(ntxt)}</pre></details>')
        return f"""<section class="it">
<div class="top">{badge}<span class="sc">{rv.get('score', '-')}점</span></div>
<h2>{e(it['title'])}</h2><p class="m">{e(it['category'])} · {e(sched)}</p>
<details class="risk" {'open' if rv.get('risks') else ''}><summary>사람이 확인할 문장 {len(rv.get('risks', []))}개</summary><ul>{risks}</ul></details>
<details><summary>블로그 글 전체 보기</summary><div class="blog">{re.sub(r'src="[^"]*/review/img/', 'src="img/', it['blog_html_final'])}</div></details>
{f'<details><summary>쓰레드</summary>{threads}<button class="btn" data-copy="th-{e(it["id"])}">쓰레드 글 복사</button><pre id="th-{e(it["id"])}" hidden>{e(chr(10).join(it.get("threads") or []))}</pre></details>' if threads else ''}
{f'<details><summary>인스타 카드뉴스 {len(it.get("cards", []))}장</summary><div class="imgs">{imgs}</div><p class="th">{e(ig.get("caption", ""))}</p></details>' if imgs else ''}
{naver}
{'' if it["status"] == "approved" else f'<a class="go" href="{e(issue)}">✅ 승인 / ❌ 반려하러 가기</a><p class="hint">열린 화면 맨 아래 댓글 칸에 <b>승인</b> 또는 <b>반려</b> 한 단어만 쓰고 등록</p>'}
</section>"""

    done_html = "".join(
        f"<li>{e(it['title'])}<br>" + " ".join(f'<a href="{e(r.get("url", ""))}">{CH.get(c, c)}</a>' for c, r in it.get("published", {}).items()) + "</li>"
        for it in done)
    page = f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow"><title>검수 {now:%m/%d}</title><style>
body{{margin:0;font:16px/1.6 system-ui,-apple-system,sans-serif;background:#f3f4f6;color:#111}}main{{max-width:720px;margin:auto;padding:16px}}
h1{{font-size:22px;margin:8px 0}}.it{{background:#fff;border-radius:14px;padding:16px;margin:14px 0;box-shadow:0 1px 2px #0001}}
.top{{display:flex;justify-content:space-between;align-items:center}}.b{{font-size:13px;font-weight:700;padding:3px 10px;border-radius:99px}}
.b.wait{{background:#fde68a}}.b.auto{{background:#dbeafe;color:#1e40af}}.b.ok{{background:#d1fae5;color:#065f46}}.sc{{font-weight:900;font-size:20px}}
h2{{font-size:18px;margin:8px 0 2px;line-height:1.4}}.m{{color:#555;font-size:14px;margin:0 0 8px}}
details{{border-top:1px solid #eee;padding:10px 0}}summary{{font-weight:700;cursor:pointer;min-height:28px}}.risk summary{{color:#b45309}}
.blog{{font-size:15px}}.blog h2{{font-size:17px}}.blog table{{border-collapse:collapse;font-size:13px}}.blog td,.blog th{{border:1px solid #ddd;padding:4px}}
.th{{white-space:pre-line;background:#f9fafb;border-radius:8px;padding:10px;font-size:15px}}pre{{white-space:pre-wrap;font:inherit;font-size:14px;background:#f9fafb;padding:10px;border-radius:8px}}
.imgs{{display:flex;gap:6px;overflow-x:auto}}.imgs img{{height:220px;border-radius:8px}}
.go{{display:block;text-align:center;background:#111;color:#fff;padding:14px;border-radius:12px;font-weight:700;text-decoration:none;margin-top:10px}}
.hint{{font-size:13px;color:#555;text-align:center;margin:6px 0 0}}
.btn{{display:inline-block;border:0;background:#03c75a;color:#fff;font:inherit;font-weight:700;padding:10px 14px;border-radius:10px;min-height:44px;margin:4px 0;text-decoration:none}}
.btn.alt{{background:#111}}.steps{{padding-left:20px}}.steps li{{margin:6px 0}}</style></head><body><main>
<h1>{now:%m월 %d일} 검수함</h1><p>검수할 글 {sum(1 for i in todo if i['status'] == 'pending' and not i.get('auto_ok'))}개 · 자동 게시 예정 {sum(1 for i in todo if i.get('auto_ok') and i['status'] == 'pending')}개 · 승인됨 {sum(1 for i in todo if i['status'] == 'approved')}개</p>
{''.join(card(i) for i in todo) or '<p class="it">지금 검수할 글이 없어요 👍</p>'}
{f'<h1>최근 게시 완료</h1><ul class="it">{done_html}</ul>' if done_html else ''}
</main>
<script>{{
document.querySelectorAll('[data-copy]').forEach(b=>b.addEventListener('click',()=>{{
  const t=document.getElementById(b.dataset.copy).textContent;
  navigator.clipboard.writeText(t).then(()=>{{b.textContent='복사됨 ✓'}}).catch(()=>{{alert('길게 눌러서 복사해 주세요')}});
}}));
document.querySelectorAll('[data-imgs]').forEach(b=>b.addEventListener('click',async()=>{{
  const urls=JSON.parse(b.dataset.imgs);
  try{{
    const files=await Promise.all(urls.map(async(u,i)=>{{const r=await fetch(u);const bl=await r.blob();return new File([bl],b.dataset.name+'_'+(i+1)+'.jpg',{{type:'image/jpeg'}})}}));
    if(navigator.canShare&&navigator.canShare({{files}})){{await navigator.share({{files}});b.textContent='공유창에서 저장 ✓';return}}
  }}catch(e){{}}
  urls.forEach(u=>{{const a=document.createElement('a');a.href=u;a.download='';document.body.appendChild(a);a.click();a.remove()}});
  b.textContent='저장 시작 ✓ (안 되면 그림을 길게 눌러 저장)';
}}));
}}</script></body></html>"""
    (OUT / "index.html").write_text(page, encoding="utf-8")
    return len(todo)


if __name__ == "__main__":
    print(f"✓ 검수 페이지: {build()}개")
