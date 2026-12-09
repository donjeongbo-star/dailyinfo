"""워드프레스 REST API (애플리케이션 비밀번호 인증)."""
from __future__ import annotations

import base64
import mimetypes
from pathlib import Path

from .. import http
from ..config import secret


def _auth(conf: dict) -> dict:
    token = base64.b64encode(f"{secret(conf['user_env'])}:{secret(conf['password_env'])}".encode()).decode()
    return {"Authorization": f"Basic {token}"}


def _tag_ids(base: str, headers: dict, names: list[str]) -> list[int]:
    ids = []
    for name in names[:10]:
        found = http.request("GET", f"{base}/tags", params={"search": name}, headers=headers)
        match = next((t for t in found if t.get("name") == name), None)
        if not match:
            try:
                match = http.request("POST", f"{base}/tags", json_body={"name": name}, headers=headers)
            except http.HttpError:
                continue
        ids.append(match["id"])
    return ids


def upload_media(conf: dict, path: Path) -> str:
    base = conf["site_url"].rstrip("/") + "/wp-json/wp/v2"
    headers = _auth(conf) | {
        "Content-Disposition": f'attachment; filename="{path.name}"',
        "Content-Type": mimetypes.guess_type(path.name)[0] or "image/jpeg",
    }
    resp = http.request("POST", f"{base}/media", data=path.read_bytes(), headers=headers)
    return resp["source_url"]


def publish(account, conf: dict, post: dict, ctx: dict) -> dict:
    base = conf["site_url"].rstrip("/") + "/wp-json/wp/v2"
    headers = _auth(conf)
    body = {
        "title": post["title"],
        "content": post["blog_html_final"],
        "excerpt": post.get("meta_description", ""),
        "status": "publish",
        "tags": _tag_ids(base, headers, post.get("keywords", [])),
    }
    if conf.get("category_id"):
        body["categories"] = [int(conf["category_id"])]
    resp = http.request("POST", f"{base}/posts", json_body=body, headers=headers)
    return {"id": resp["id"], "url": resp.get("link", "")}
