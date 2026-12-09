"""Claude 예약 작업이 직접 글을 쓰는 통로 (API 키 불필요).

예약 작업(Claude)이 하는 일:
    python -m autospin.drafts plan          # 오늘 쓸 주제 고르기 → drafts/<날짜>/plan.json
    python -m autospin.drafts step          # 다음에 써야 할 답의 '요청서'(*.prompt.md)를 만든다
      → 요청서를 읽고, 같은 이름의 .json 답 파일을 쓴다 (예: 1/article_0.json)
    python -m autospin.drafts step          # 반복. "모두 완료"가 나오면
    git add drafts && git commit && git push   # → GitHub '3. Claude 글 받기'가 카드·검수·게시 처리

요청서는 API용 프롬프트와 글자 하나 다르지 않다(writer.py 그대로). 그래서 채점 기준·말투·형식이 같다.
채점(review)은 '이 글을 쓰지 않은 외부 편집장' 입장으로 따로 한다. 80점 미만이면 지적을 반영해 다시 쓴다.

GitHub 쪽(generate)은 DraftWriter로 final.json을 읽어 기존 흐름(쿠팡·카드뉴스·검수·게시)에 그대로 태운다.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import config
from .history import History
from .writer import ClaudeWriter, WriterError

ROOT = Path(__file__).resolve().parent.parent
DRAFTS = ROOT / "drafts"


def _today() -> str:
    return datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat()


class NeedAnswer(Exception):
    def __init__(self, system: str, prompt: str):
        super().__init__("answer needed")
        self.system, self.prompt = system, prompt


class _PromptWriter(ClaudeWriter):
    """API를 부르는 대신 프롬프트를 꺼내 준다."""

    def __init__(self, today):
        self.model, self.api_key, self.today = "claude-scheduled-task", "", today

    def _ask(self, system, prompt, max_tokens=8000, web_search=0):
        raise NeedAnswer(system, prompt)


# ------------------------------------------------------------------ plan
def cmd_plan(date: str) -> int:
    from .cli import _all_items, _next_data_topic
    cfg = config.load()
    day = DRAFTS / date
    if (day / "plan.json").exists():
        print(f"이미 계획이 있습니다: {day / 'plan.json'}")
        return 0
    hist, existing = History(), _all_items()
    plan = []
    for acc in cfg.accounts:
        if not acc.data_region or not acc.enabled_channels():
            continue
        done = [it for it in existing if it["account"] == acc.id and it["date"] == date]
        tried: list[str] = []
        # 80점 미달로 버려질 때를 대비해 필요한 수 + 1개 예비
        for _ in range(max(0, acc.posts_per_day - len(done)) + 1):
            try:
                topic, category, research = _next_data_topic(acc, hist, existing, tried)
            except RuntimeError as e:
                print(f"  · {e}")
                break
            tried.append(topic["source_id"])
            plan.append({"k": len(plan) + 1, "account": acc.id, "category": category, "topic": topic, "research": research})
    day.mkdir(parents=True, exist_ok=True)
    (day / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    for p in plan:
        print(f"  {p['k']}. [{p['category']}] {p['topic']['title']}")
    print(f"✓ 주제 {len(plan)}개 → {day / 'plan.json'} (마지막 1개는 예비)")
    return 0


# ------------------------------------------------------------------ step
def _load(p: Path):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def _write_prompt(path: Path, need: NeedAnswer, note: str) -> None:
    path.write_text(f"""# 요청서 — 답은 `{path.name.replace('.prompt.md', '.json')}` 에 JSON만 저장

{note}

## system
{need.system}

## user
{need.prompt}
""", encoding="utf-8")


def _advance(entry: dict, folder: Path, cfg, writer: _PromptWriter) -> str:
    """한 주제를 가능한 데까지 진행. 반환: 'done' | 'dropped' | 대기 중인 요청서 경로."""
    from .cli import _score
    acc = cfg.account(entry["account"])
    q = cfg.settings.get("quality") or {}
    min_score = int(q.get("min_score", 80))
    max_rewrites = int(q.get("max_rewrites", 2))
    min_chars = int(cfg.settings.get("blog_min_chars", 1500))
    topic, category, research = entry["topic"], entry["category"], entry["research"]
    folder.mkdir(parents=True, exist_ok=True)

    best = None
    feedback = ""
    for rnd in range(max_rewrites + 1):
        art = _load(folder / f"article_{rnd}.json")
        if art is None:
            try:
                writer.article(acc, category, topic, min_chars, research, feedback=feedback)
            except NeedAnswer as need:
                p = folder / f"article_{rnd}.prompt.md"
                _write_prompt(p, need, "역할: 블로그 필자. 아래 지시를 그대로 따라 글을 쓴다.")
                return str(p)
        for k in ("title", "blog_html"):
            if not art.get(k):
                raise WriterError(f"{folder}/article_{rnd}.json 에 '{k}' 가 없습니다")
        rv = _load(folder / f"review_{rnd}.json")
        if rv is None:
            try:
                writer.review(acc, category, topic, art, research)
            except NeedAnswer as need:
                p = folder / f"review_{rnd}.prompt.md"
                _write_prompt(p, need, "역할: 이 글을 쓰지 않은 외부 편집장. 방금 쓴 글이라도 처음 보는 남의 글처럼 깎으면서 채점한다. "
                                       "점수를 후하게 주면 나쁜 글이 독자에게 나간다.")
                return str(p)
        rv = _score(rv)
        if not best or rv["score"] > best[1]["score"]:
            best = (art, rv)
        if rv["score"] >= min_score:
            break
        feedback = rv.get("feedback", "")
    if best[1]["score"] < min_score:
        (folder / "dropped.json").write_text(json.dumps({"score": best[1]["score"]}, ensure_ascii=False), encoding="utf-8")
        return "dropped"
    art, rv = best
    spins = _load(folder / "spins.json")
    if spins is None:
        try:
            writer.spins(acc, art, list(acc.enabled_channels()))
        except NeedAnswer as need:
            p = folder / "spins.prompt.md"
            _write_prompt(p, need, "역할: SNS 담당자. 위 글을 각 플랫폼 문법으로 다시 쓴다.")
            return str(p)
    final = {"source_id": topic["source_id"], "account": entry["account"], "article": art, "review": rv, "spins": spins}
    (folder / "final.json").write_text(json.dumps(final, ensure_ascii=False, indent=1), encoding="utf-8")
    return "done"


def cmd_step(date: str) -> int:
    cfg = config.load()
    day = DRAFTS / date
    plan = _load(day / "plan.json")
    if plan is None:
        print("plan.json 이 없습니다 — 먼저 `python -m autospin.drafts plan`")
        return 2
    writer = _PromptWriter(datetime.fromisoformat(date).date())
    need_per_acc = {a.id: a.posts_per_day for a in cfg.accounts}
    done_per_acc: dict[str, int] = {}
    pending = []
    for entry in plan:
        if done_per_acc.get(entry["account"], 0) >= need_per_acc.get(entry["account"], 0):
            continue  # 필요한 수만큼 완성했으면 예비 주제는 건너뜀
        folder = day / str(entry["k"])
        if (folder / "final.json").exists():
            state = "done"
        elif (folder / "dropped.json").exists():
            state = "dropped"
        else:
            state = _advance(entry, folder, cfg, writer)
        if state == "done":
            done_per_acc[entry["account"]] = done_per_acc.get(entry["account"], 0) + 1
            print(f"  ✓ {entry['k']}. {entry['topic']['title']}")
        elif state == "dropped":
            print(f"  ✗ {entry['k']}. 80점 미달로 버림 → 예비 주제로")
        else:
            pending.append(state)
            print(f"  ▶ {entry['k']}. 다음 할 일: {state}")
            break  # 한 번에 하나씩 (순서대로)
    if pending:
        return 1
    print(f"✓ 모두 완료 — 완성 {sum(done_per_acc.values())}개. 이제 git add drafts && commit && push")
    return 0


def finals(date: str) -> list[dict]:
    day = DRAFTS / date
    plan = _load(day / "plan.json") or []
    out = []
    for entry in plan:
        f = _load(day / str(entry["k"]) / "final.json")
        if f:
            out.append(dict(f, topic=entry["topic"], category=entry["category"], research=entry["research"]))
    return out


class DraftWriter:
    """GitHub 쪽: Claude 예약 작업이 써 둔 final.json을 글쓰기 AI처럼 돌려준다."""

    model = "claude-scheduled-task"

    def __init__(self, date: str):
        self.items = finals(date)
        if not self.items:
            raise WriterError(f"drafts/{date} 에 완성된 글이 없습니다")
        self._by_sid = {f["source_id"]: f for f in self.items}
        from .cli import _all_items
        self._given = {it.get("source_id") for it in _all_items() if it.get("source_id")}  # 이미 검수 대기에 올라간 글

    def next_topic(self, account_id: str, tried: list[str]):
        for f in self.items:
            if f["account"] == account_id and f["source_id"] not in tried and f["source_id"] not in self._given:
                self._given.add(f["source_id"])
                return f["topic"], f["category"], f["research"]
        raise RuntimeError("Claude가 써 둔 글을 모두 썼습니다")

    def _get(self, topic):
        f = self._by_sid.get(topic.get("source_id"))
        if not f:
            raise WriterError(f"이 주제의 초안이 없습니다: {topic.get('title')}")
        return f

    def article(self, account, category, topic, min_chars, research=None, feedback=""):
        return self._get(topic)["article"]

    def review(self, account, category, topic, art, research):
        return dict(self._get_by_title(art["title"])["review"])

    def _get_by_title(self, title):
        for f in self.items:
            if f["article"]["title"] == title:
                return f
        raise WriterError(f"초안을 찾지 못했습니다: {title}")

    def spins(self, account, article, channels):
        return self._get_by_title(article["title"])["spins"] or {}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="autospin.drafts")
    ap.add_argument("cmd", choices=["plan", "step"])
    ap.add_argument("--date", default=_today())
    args = ap.parse_args(argv)
    return cmd_plan(args.date) if args.cmd == "plan" else cmd_step(args.date)


if __name__ == "__main__":
    sys.exit(main())
