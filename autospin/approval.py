"""승인 대기열: GitHub Issues (휴대폰 GitHub 앱에서 라벨 하나로 승인/반려).

라벨
  대기  : 새로 생성된 글 (자동)
  승인  : 이 라벨을 붙이면 예약 시간에 발행
  반려  : 이 라벨을 붙이면 발행 안 하고 닫음 (주제는 이력에 남겨 다시 안 씀)
"""
from __future__ import annotations

import json
import os
import urllib.parse
from pathlib import Path

from . import http
from .config import ROOT

LABEL_PENDING, LABEL_APPROVED, LABEL_REJECTED, LABEL_BASE = "대기", "승인", "반려", "autospin"
LABEL_COLORS = {LABEL_PENDING: "fbca04", LABEL_APPROVED: "0e8a16", LABEL_REJECTED: "b60205", LABEL_BASE: "5319e7"}


class GitHubQueue:
    def __init__(self):
        self.repo = os.environ["GITHUB_REPOSITORY"]
        self.token = os.environ["GITHUB_TOKEN"]
        self.api = f"https://api.github.com/repos/{self.repo}"
        self.branch = os.environ.get("GITHUB_REF_NAME", "main")

    def _h(self):
        return {"Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json"}

    def file_url(self, rel: str, raw: bool = False) -> str:
        url = f"https://github.com/{self.repo}/blob/{self.branch}/{urllib.parse.quote(rel)}"
        return url + "?raw=true" if raw else url

    def ensure_labels(self):
        existing = {l["name"] for l in http.request("GET", f"{self.api}/labels", params={"per_page": 100}, headers=self._h())}
        for name, color in LABEL_COLORS.items():
            if name not in existing:
                http.request("POST", f"{self.api}/labels", json_body={"name": name, "color": color}, headers=self._h())

    def create(self, title: str, body: str) -> int:
        resp = http.request("POST", f"{self.api}/issues", headers=self._h(), json_body={
            "title": title, "body": body[:65000], "labels": [LABEL_BASE, LABEL_PENDING]})
        return resp["number"]

    def open_issues(self) -> list[dict]:
        out, page = [], 1
        while True:
            batch = http.request("GET", f"{self.api}/issues", headers=self._h(), params={
                "labels": LABEL_BASE, "state": "open", "per_page": 100, "page": page})
            out += [{"number": i["number"], "labels": [l["name"] for l in i["labels"]]} for i in batch]
            if len(batch) < 100:
                return out
            page += 1

    def comment(self, number: int, text: str):
        http.request("POST", f"{self.api}/issues/{number}/comments", json_body={"body": text}, headers=self._h())

    def close(self, number: int, reason: str = "completed"):
        http.request("PATCH", f"{self.api}/issues/{number}", headers=self._h(),
                     json_body={"state": "closed", "state_reason": reason})


class LocalQueue:
    """드라이런/로컬 테스트용 (data/local_issues.json)."""

    path = ROOT / "data" / "local_issues.json"

    def __init__(self):
        self.data = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {"issues": []}

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")

    def file_url(self, rel: str, raw: bool = False) -> str:
        return str(ROOT / rel)

    def ensure_labels(self):
        pass

    def create(self, title, body):
        n = len(self.data["issues"]) + 1
        self.data["issues"].append({"number": n, "title": title, "body": body, "labels": [LABEL_BASE, LABEL_PENDING],
                                    "state": "open", "comments": []})
        self._save()
        return n

    def _get(self, n):
        return next(i for i in self.data["issues"] if i["number"] == n)

    def open_issues(self):
        return [{"number": i["number"], "labels": i["labels"]} for i in self.data["issues"] if i["state"] == "open"]

    def comment(self, n, text):
        self._get(n)["comments"].append(text)
        self._save()

    def close(self, n, reason="completed"):
        self._get(n)["state"] = "closed"
        self._save()

    def add_label(self, n, label):  # 테스트용: 휴대폰에서 라벨 붙이는 동작 흉내
        self._get(n)["labels"].append(label)
        self._save()


def make_queue():
    if os.environ.get("GITHUB_TOKEN") and os.environ.get("GITHUB_REPOSITORY") and not os.environ.get("AUTOSPIN_DRY_RUN"):
        return GitHubQueue()
    return LocalQueue()
