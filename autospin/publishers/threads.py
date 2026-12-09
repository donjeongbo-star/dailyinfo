"""Meta Threads API: 텍스트 타래(첫 글 + 답글 체인) 발행."""
from __future__ import annotations

import time

from .. import http
from ..config import secret

BASE = "https://graph.threads.net/v1.0"


def _post(user_id: str, token: str, text: str, reply_to: str | None = None, image_url: str = "") -> str:
    params = {"media_type": "IMAGE" if image_url else "TEXT", "text": text[:500], "access_token": token}
    if image_url:
        params["image_url"] = image_url  # 텍스트만보다 이미지 있는 글이 반응이 좋음
    if reply_to:
        params["reply_to_id"] = reply_to
    container = http.request("POST", f"{BASE}/{user_id}/threads", params=params)
    time.sleep(3)  # Meta 권장: 컨테이너 생성 후 잠시 대기
    published = http.request("POST", f"{BASE}/{user_id}/threads_publish",
                             params={"creation_id": container["id"], "access_token": token})
    return published["id"]


def publish(account, conf: dict, post: dict, ctx: dict) -> dict:
    user_id, token = secret(conf["user_id_env"]), secret(conf["token_env"])
    link = ctx.get("blog_url", "")
    texts = []
    for t in post.get("threads") or []:
        t = t.replace("{LINK}", link).strip() if link else t.replace("{LINK}", "").strip()
        if t:
            texts.append(t)
    if not texts:
        raise ValueError("쓰레드 문구가 없습니다")
    first = _post(user_id, token, texts[0], image_url=ctx.get("threads_image", ""))
    prev = first
    for t in texts[1:]:
        time.sleep(5)
        prev = _post(user_id, token, t, reply_to=prev)
    info = http.request("GET", f"{BASE}/{first}", params={"fields": "permalink", "access_token": token})
    return {"id": first, "url": info.get("permalink", "")}
