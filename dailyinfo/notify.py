"""구독자에게 보내기 — 단계별.

1단계 (무료, 지금)
  · 카카오 채널 '포스트'용 문구를 매일 site/kakao/post_<지역>.txt 로 생성 (복사→붙여넣기 1분)
  · 웰컴 메시지 문구 site/kakao/welcome.txt (채널 관리자센터에 한 번만 설정)
  · 텔레그램 채널 자동 발송 (완전 무료, 푸시 알림 O)

2단계 (유료, 친구 수백 명 이후)
  · 지정 요일(기본 월·목)에 카톡 '메시지 보내기'용 광고성 발송문 생성 → site/kakao/send_<지역>.txt
  · 같은 날 아침 내 텔레그램으로 "오늘 카톡 보낼 날" 알림 + 문구 전송 → 관리자센터에 붙여넣고 지역 그룹 지정 발송

3단계 (완전 자동)는 수신동의 받은 전화번호가 필요해 별도 작업 (README 참고)
"""
from __future__ import annotations

import os
from datetime import date

from . import http
from .analyze import SIDO_ORDER, SIDO_SLUG

TG_API = "https://api.telegram.org/bot{token}/sendMessage"
WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def _footer_ad(cfg: dict) -> str:
    k = cfg.get("kakao", {})
    return (f"\n\n수신거부: 채널 홈 > 채널 차단\n문의: {k.get('contact', '채널 1:1 채팅')}")


def kakao_texts(cfg: dict, today: date, digest: dict) -> dict[str, str]:
    """파일명 → 내용. 매일 포스트 + (발송 요일이면) 광고성 발송문."""
    base = cfg["site"]["base_url"].rstrip("/")
    k = cfg.get("kakao", {})
    out: dict[str, str] = {}
    nat = "\n\n".join(digest["threads"][:2])
    out["post_national.txt"] = f"{nat}\n\n👉 전체 보기: {base}/"
    for s in SIDO_ORDER:
        body = "\n\n".join(digest["regions"][s][:2])
        out[f"post_{SIDO_SLUG[s]}.txt"] = f"{body}\n\n👉 {s} 전체 보기: {base}/region/{SIDO_SLUG[s]}/"

    out["welcome.txt"] = (
        f"반가워요! {cfg['site']['name']}입니다 😊\n"
        "청약 일정, 청년·지역 지원금, 생활용품 최저가를 매일 아침 정리해요.\n\n"
        "📍 사는 지역을 눌러 바로 확인하세요\n"
        + "\n".join(f"· {s}: {base}/region/{SIDO_SLUG[s]}/" for s in ["서울", "경기", "인천", "부산", "대구"])
        + f"\n· 다른 지역: {base}/region/\n\n"
        "🎓 내 나이로 받을 수 있는 청년지원금 찾기\n"
        f"{base}/youth/\n\n"
        "채팅창에 사는 지역(예: 대전)을 남겨주시면 그 지역 소식 위주로 보내드릴게요!")

    if is_send_day(cfg, today):
        for key, texts, link in [("national", digest["threads"], f"{base}/")] + [
                (SIDO_SLUG[s], digest["regions"][s], f"{base}/region/{SIDO_SLUG[s]}/") for s in SIDO_ORDER]:
            body = "\n\n".join(texts[:2])
            msg = f"(광고) {cfg['site']['name']}\n\n{body}\n\n👉 자세히: {link}{_footer_ad(cfg)}"
            out[f"send_{key}.txt"] = msg[:1300]  # 브랜드 메시지 텍스트형 최대 1,300자
    return out


def is_send_day(cfg: dict, today: date) -> bool:
    k = cfg.get("kakao", {})
    if k.get("stage", 1) < 2:
        return False
    return WEEKDAYS[today.weekday()] in [d.lower()[:3] for d in k.get("send_days", ["mon", "thu"])]


def _tg(token: str, chat: str, text: str) -> None:
    http.request("POST", TG_API.format(token=token), json_body={
        "chat_id": chat, "text": text[:4000], "disable_web_page_preview": False})


def telegram(cfg: dict, digest: dict, today: date, kakao: dict[str, str], dry: bool = False) -> list[str]:
    """텔레그램 채널 발송 + 관리자 알림. 보낸 대상 목록 반환."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    tg = cfg.get("telegram", {}) or {}
    base = cfg["site"]["base_url"].rstrip("/")
    sent = []
    jobs = []
    if tg.get("national"):
        jobs.append((tg["national"], "\n\n".join(digest["threads"])))
    for s, chat in (tg.get("regions") or {}).items():
        if s in digest["regions"] and chat:
            jobs.append((chat, "\n\n".join(digest["regions"][s])))
    admin = os.environ.get("TELEGRAM_ADMIN_CHAT_ID", "")
    if admin:
        if is_send_day(cfg, today):
            mine = cfg.get("kakao", {}).get("my_region", "")
            key = f"send_{SIDO_SLUG[mine]}.txt" if mine in SIDO_SLUG else "send_national.txt"
            jobs.append((admin, "📣 오늘은 카톡 발송일이에요!\n오전 8시 이후(야간 광고 발송 제한) 관리자센터 > 메시지 보내기 > 친구 그룹 지정 발송에 아래 문구를 붙여넣으세요."
                                f"\n(지역별 문구: {base}/kakao/)\n\n----\n{kakao.get(key, '')}"))
        else:
            jobs.append((admin, f"✅ {today:%m/%d} 사이트 갱신 완료. 카카오 포스트용 문구: {base}/kakao/"))
    for chat, text in jobs:
        if dry or not token:
            sent.append(f"{chat} (미발송: {'드라이런' if dry else '토큰 없음'})")
            continue
        _tg(token, chat, text)
        sent.append(chat)
    return sent


# ================================================================ 웹 푸시 (OneSignal, 무료)
ONESIGNAL_API = "https://api.onesignal.com/notifications"


def _push_lines(texts: list[str], limit: int = 3) -> list[str]:
    lines = [l[2:].strip() for t in texts for l in t.splitlines() if l.startswith("- ")]
    return lines[:limit]


def push_messages(cfg: dict, today: date, digest: dict) -> list[dict]:
    """지역 태그별 알림 내용. 내용 없는 지역은 보내지 않음(알림 피로 방지)."""
    base = cfg["site"]["base_url"].rstrip("/")
    wp = cfg.get("webpush") or {}
    msgs = []
    nat_src = digest["threads"][:2] if wp.get("include_prices") else digest["threads"][:1]
    nat = _push_lines(nat_src)
    if nat:
        msgs.append({"tag": "national", "title": f"📌 {today:%m/%d} 오늘 챙길 돈 정보",
                     "body": " · ".join(nat), "url": f"{base}/"})
    for s in SIDO_ORDER:
        lines = _push_lines(digest["regions"][s][:2])
        if lines:
            msgs.append({"tag": SIDO_SLUG[s], "title": f"📍 {s} 오늘 돈정보 ({today:%m/%d})",
                         "body": " · ".join(lines), "url": f"{base}/region/{SIDO_SLUG[s]}/"})
    return msgs


def onesignal(cfg: dict, today: date, digest: dict, dry: bool = False) -> list[str]:
    wp = cfg.get("webpush") or {}
    app_id, key = wp.get("onesignal_app_id", ""), os.environ.get("ONESIGNAL_REST_KEY", "")
    msgs = push_messages(cfg, today, digest)
    if not app_id:
        return []
    when = f"{today} {wp.get('send_time', '08:00')}:00 GMT+0900"
    sent = []
    for m in msgs:
        if dry or not key:
            sent.append(f"{m['tag']} (미발송: {'드라이런' if dry else 'ONESIGNAL_REST_KEY 없음'})")
            continue
        http.request("POST", ONESIGNAL_API, headers={"Authorization": f"Key {key}"}, json_body={
            "app_id": app_id, "target_channel": "push",
            "filters": [{"field": "tag", "key": "region", "relation": "=", "value": m["tag"]}],
            "headings": {"en": m["title"], "ko": m["title"]},
            "contents": {"en": m["body"][:180], "ko": m["body"][:180]},
            "url": m["url"], "send_after": when,
            "idempotency_key": f"{today}-{m['tag']}",  # 재실행해도 중복 발송 안 됨
        })
        sent.append(m["tag"])
    return sent
