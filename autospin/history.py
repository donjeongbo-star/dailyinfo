"""발행 이력 + 주제 중복 검사 (한국어에 강한 글자 2-gram 유사도)."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .config import ROOT

HISTORY_PATH = ROOT / "data" / "history.json"


def _bigrams(text: str) -> set[str]:
    t = re.sub(r"[^0-9a-zA-Z가-힣]", "", text.lower())
    return {t[i:i + 2] for i in range(len(t) - 1)} or {t}


def similarity(a: str, b: str) -> float:
    x, y = _bigrams(a), _bigrams(b)
    return len(x & y) / len(x | y) if x and y else 0.0


class History:
    def __init__(self, path: Path = HISTORY_PATH):
        self.path = path
        self.data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"posts": []}

    def titles(self, account_id: str | None = None, limit: int = 200) -> list[str]:
        posts = [p for p in self.data["posts"] if account_id is None or p["account"] == account_id]
        return [p["title"] for p in posts[-limit:]]

    def is_duplicate(self, title: str, threshold: float, extra: list[str] | None = None) -> str | None:
        """전 계정 이력 + 이번 배치(extra)와 비교. 비슷한 제목이 있으면 그 제목을 반환."""
        for old in self.titles(None, 2000) + (extra or []):
            if similarity(title, old) >= threshold:
                return old
        return None

    def add(self, entry: dict) -> None:
        self.data["posts"].append(entry)

    def category_counts(self, account_id: str) -> dict[str, int]:
        counts: dict[str, int] = {}
        for p in self.data["posts"]:
            if p["account"] == account_id:
                counts[p["category"]] = counts.get(p["category"], 0) + 1
        return counts

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
