"""카카오톡 '나에게 보내기' — 사장님 검수 알림.

필요한 GitHub Secrets
  KAKAO_REST_KEY      카카오 디벨로퍼스 앱의 REST API 키
  KAKAO_CLIENT_SECRET (선택) 앱에서 Client Secret을 '사용함'으로 켰을 때만
  KAKAO_TOKEN_PASS    아무 긴 문장 (토큰을 암호화해 저장소에 보관하는 비밀번호)

토큰은 data/kakao_token.enc 에 암호화돼 저장됩니다(공개 저장소여도 안전).
카카오 리프레시 토큰은 2개월 유효하고 1개월 남으면 새로 발급되므로, 매번 받은 새 토큰을 저장해
사람이 다시 로그인할 필요가 없게 합니다.

  python -m autospin.kakao_me connect <인가코드>   최초 1회 연결
  python -m autospin.kakao_me test                 테스트 메시지
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
from pathlib import Path

import yaml

from . import http
from .config import ROOT

TOKEN_FILE = ROOT / "data" / "kakao_token.enc"
AUTH = "https://kauth.kakao.com/oauth/token"
MEMO = "https://kapi.kakao.com/v2/api/talk/memo/default/send"


def site_url(path: str = "") -> str:
    p = ROOT / "config.yaml"
    if not p.exists():
        return ""
    base = (yaml.safe_load(p.read_text(encoding="utf-8")) or {}).get("site", {}).get("base_url", "").rstrip("/")
    return f"{base}/{path}" if base else ""


def redirect_uri() -> str:
    return site_url("kakao-auth.html")


def _fernet():
    from cryptography.fernet import Fernet
    pw = os.environ.get("KAKAO_TOKEN_PASS", "")
    if not pw:
        raise RuntimeError("GitHub Secret 'KAKAO_TOKEN_PASS' 가 없습니다")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(pw.encode()).digest()))


def _save(tok: dict) -> None:
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_FILE.write_bytes(_fernet().encrypt(json.dumps(tok).encode()))


def _load() -> dict:
    if not TOKEN_FILE.exists():
        raise RuntimeError("카카오가 아직 연결되지 않았습니다 (가이드의 '카톡 연결' 워크플로 실행)")
    return json.loads(_fernet().decrypt(TOKEN_FILE.read_bytes()))


def _mask(v: str) -> None:
    if os.environ.get("GITHUB_ACTIONS") and v:
        print(f"::add-mask::{v}")  # Actions 기록에 토큰이 찍히지 않게


def _client() -> dict:
    d = {"client_id": os.environ.get("KAKAO_REST_KEY", "")}
    if not d["client_id"]:
        raise RuntimeError("GitHub Secret 'KAKAO_REST_KEY' 가 없습니다")
    if os.environ.get("KAKAO_CLIENT_SECRET"):
        d["client_secret"] = os.environ["KAKAO_CLIENT_SECRET"]
    return d


def connect(code: str) -> None:
    resp = http.request("POST", AUTH, form={"grant_type": "authorization_code", "redirect_uri": redirect_uri(),
                                            "code": code.strip()} | _client(), retries=1)
    _mask(resp.get("access_token", ""))
    _mask(resp.get("refresh_token", ""))
    if "refresh_token" not in resp:
        raise RuntimeError(f"토큰 발급 실패: {resp}")
    _save({"refresh_token": resp["refresh_token"]})
    print("✓ 카카오 연결 완료 (토큰 암호화 저장)")


def _access_token() -> str:
    tok = _load()
    resp = http.request("POST", AUTH, form={"grant_type": "refresh_token",
                                            "refresh_token": tok["refresh_token"]} | _client())
    _mask(resp.get("access_token", ""))
    if resp.get("refresh_token"):  # 만료 1개월 전부터 새로 발급됨 → 반드시 교체 저장
        _mask(resp["refresh_token"])
        _save({"refresh_token": resp["refresh_token"]})
        print("  · 카카오 리프레시 토큰 갱신·저장")
    return resp["access_token"]


def send(text: str, url: str, button: str = "열기") -> None:
    url = url or site_url("")
    template = {"object_type": "text", "text": text[:200],  # 텍스트형 최대 200자
                "link": {"web_url": url, "mobile_web_url": url}, "button_title": button[:14]}
    http.request("POST", MEMO, headers={"Authorization": f"Bearer {_access_token()}"},
                 form={"template_object": json.dumps(template, ensure_ascii=False)})


OUTBOX = ROOT / "data" / "kakao_outbox.json"


def notify(text: str, url: str, button: str = "열기") -> bool:
    """설정 안 돼 있거나 실패해도 전체 작업은 계속. 성공 여부 반환.
    KAKAO_DEFER=1 이면 보관만 했다가 사이트 배포 뒤 `flush` 로 보냄(검수 페이지가 먼저 올라가야 하니까)."""
    if os.environ.get("KAKAO_DEFER"):
        box = json.loads(OUTBOX.read_text(encoding="utf-8")) if OUTBOX.exists() else []
        box.append({"text": text, "url": url, "button": button})
        OUTBOX.parent.mkdir(parents=True, exist_ok=True)
        OUTBOX.parent.mkdir(parents=True, exist_ok=True)
        OUTBOX.write_text(json.dumps(box, ensure_ascii=False), encoding="utf-8")
        print("  · 카톡 알림 보관 (배포 후 발송)")
        return True
    if os.environ.get("AUTOSPIN_DRY_RUN") or os.environ.get("DAILYINFO_DRY_RUN"):
        print("  · [카톡 미리보기]\n    " + text.replace("\n", "\n    ") + f"\n    [{button}] {url}")
        return False
    if not os.environ.get("KAKAO_REST_KEY") or not TOKEN_FILE.exists():
        print("  · 카톡 알림 건너뜀 (아직 연결 안 됨)")
        return False
    try:
        send(text, url, button)
        print("  ✓ 카톡 알림 전송")
        return True
    except Exception as e:
        print(f"  ⚠️ 카톡 알림 실패: {e}")
        return False


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "connect":
        connect(sys.argv[2])
        send("✅ 오늘의 돈정보 검수 알림이 연결됐어요. 매일 아침 여기로 검수 요청이 와요.", site_url("review/"), "검수 페이지")
    elif len(sys.argv) >= 2 and sys.argv[1] == "flush":
        box = json.loads(OUTBOX.read_text(encoding="utf-8")) if OUTBOX.exists() else []
        for m in box:
            notify(m["text"], m["url"], m["button"])
        OUTBOX.unlink(missing_ok=True)
    elif len(sys.argv) >= 2 and sys.argv[1] == "test":
        send("🔔 테스트 메시지입니다.", site_url("review/"), "검수 페이지")
    else:
        print(__doc__)
