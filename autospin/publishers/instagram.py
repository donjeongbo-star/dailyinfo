"""Instagram Graph API: 카드뉴스 캐러셀 발행 (비즈니스/크리에이터 계정 필요)."""
from __future__ import annotations

import os
import time

from .. import http
from ..config import secret

BASE = os.environ.get("IG_GRAPH_BASE", "https://graph.facebook.com/v21.0")


def _wait_ready(container_id: str, token: str, tries: int = 20) -> None:
    for _ in range(tries):
        st = http.request("GET", f"{BASE}/{container_id}", params={"fields": "status_code", "access_token": token})
        code = st.get("status_code")
        if code == "FINISHED":
            return
        if code in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"인스타 컨테이너 처리 실패: {st}")
        time.sleep(5)
    raise TimeoutError("인스타 이미지 처리 대기 시간 초과")


def publish(account, conf: dict, post: dict, ctx: dict) -> dict:
    user_id, token = secret(conf["user_id_env"]), secret(conf["token_env"])
    urls: list[str] = ctx["image_urls"]
    ig = post.get("instagram") or {}
    tags = " ".join("#" + h.lstrip("#").replace(" ", "") for h in ig.get("hashtags", [])[:15])
    caption = f"{ig.get('caption', post['title'])}\n\n{tags}".strip()[:2200]

    if len(urls) == 1:
        c = http.request("POST", f"{BASE}/{user_id}/media",
                         params={"image_url": urls[0], "caption": caption, "access_token": token})
        creation = c["id"]
    else:
        children = []
        for u in urls[:10]:
            c = http.request("POST", f"{BASE}/{user_id}/media",
                             params={"image_url": u, "is_carousel_item": "true", "access_token": token})
            children.append(c["id"])
        for cid in children:
            _wait_ready(cid, token)
        c = http.request("POST", f"{BASE}/{user_id}/media", params={
            "media_type": "CAROUSEL", "children": ",".join(children), "caption": caption, "access_token": token})
        creation = c["id"]
    _wait_ready(creation, token)
    pub = http.request("POST", f"{BASE}/{user_id}/media_publish",
                       params={"creation_id": creation, "access_token": token})
    info = http.request("GET", f"{BASE}/{pub['id']}", params={"fields": "permalink", "access_token": token})
    return {"id": pub["id"], "url": info.get("permalink", "")}
