"""AI 글쓰기 비교: 같은 주제를 Gemini(무료)와 Claude(유료)로 각각 써서 나란히 보기.

    python -m autospin.compare                # 오늘 1순위 주제
    python -m autospin.compare --query 에너지  # 제목에 '에너지'가 든 주제

키가 있는 AI만 돌린다. 결과는 compare/result.json (게시하지 않음).
채점은 가능하면 같은 심사위원(Claude가 있으면 Claude, 없으면 Gemini)이 둘 다 매긴다.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import time
from pathlib import Path

from . import config
from .cli import FEED_PATH, _next_data_topic, _score
from .history import History
from .writer import WriterError, make_writer

OUT = Path(__file__).resolve().parent.parent / "compare"


def _pick_topic(acc, query: str):
    if query:
        feed = json.loads(FEED_PATH.read_text(encoding="utf-8")).get(acc.data_region, [])
        for f in feed:
            if query in f["title"]:
                cat = "생활 최저가" if f["category"] == "최저가" else f["category"]
                if cat not in acc.categories:
                    cat = acc.categories[0]
                topic = {"title": f["title"], "keyword": f.get("keyword", ""), "intent": f.get("intent", "정보"),
                         "angle": f.get("angle", ""), "source": "data", "source_id": f["source_id"],
                         "region": f.get("region", ""), "kind": f["category"]}
                return topic, cat, f["research"]
        print(f"  · '{query}' 주제가 없어 오늘 1순위로 대신합니다")
    return _next_data_topic(acc, History(), [], [])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--query", default="")
    args = ap.parse_args()
    cfg = config.load()
    acc = next(a for a in cfg.accounts if a.data_region)
    topic, category, research = _pick_topic(acc, args.query.strip())
    print(f"주제: {topic['title']} ({category})")
    min_chars = int(cfg.settings.get("blog_min_chars", 1500))

    providers = [p for p, k in (("gemini", "GEMINI_API_KEY"), ("claude", "ANTHROPIC_API_KEY")) if os.environ.get(k)]
    if not providers:
        print("GEMINI_API_KEY / ANTHROPIC_API_KEY 둘 다 없습니다")
        return 1
    writers = {p: make_writer(cfg.settings.get("model", "claude-sonnet-5-5"), provider=p) for p in providers}
    judge_name = "claude" if "claude" in writers else "gemini"
    judge = writers[judge_name]

    results = []
    for p, w in writers.items():
        t0 = time.time()
        try:
            art = w.article(acc, category, topic, min_chars, research)
            rv = _score(judge.review(acc, category, topic, art, research))
            results.append({"provider": p, "model": getattr(w, "model", "mock"), "seconds": round(time.time() - t0),
                            "title": art.get("title", ""), "blog_html": art.get("blog_html", ""),
                            "chars": len(html.unescape(__import__("re").sub(r"<[^>]+>", "", art.get("blog_html", "")))),
                            "score": rv.get("score"), "scores": rv.get("scores", {}),
                            "risks": rv.get("risks", []), "feedback": rv.get("feedback", "")})
            print(f"✓ {p}: {rv.get('score')}점 {rv.get('scores')} ({round(time.time() - t0)}초)")
        except (WriterError, Exception) as e:  # 한쪽이 실패해도 다른 쪽은 보여줌
            results.append({"provider": p, "model": getattr(w, "model", ""), "error": str(e)[:500]})
            print(f"✗ {p}: {e}")

    OUT.mkdir(exist_ok=True)
    data = {"topic": topic, "category": category, "judge": judge_name, "results": results}
    (OUT / "result.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
