"""구글 Blogger API v3 (OAuth refresh token)."""
from __future__ import annotations

from .. import http
from ..config import secret


def _access_token(conf: dict) -> str:
    resp = http.request("POST", "https://oauth2.googleapis.com/token", form={
        "client_id": secret(conf["client_id_env"]),
        "client_secret": secret(conf["client_secret_env"]),
        "refresh_token": secret(conf["refresh_token_env"]),
        "grant_type": "refresh_token",
    })
    return resp["access_token"]


def publish(account, conf: dict, post: dict, ctx: dict) -> dict:
    blog_id = secret(conf["blog_id_env"])
    resp = http.request(
        "POST", f"https://www.googleapis.com/blogger/v3/blogs/{blog_id}/posts/",
        headers={"Authorization": f"Bearer {_access_token(conf)}"},
        json_body={"title": post["title"], "content": post["blog_html_final"],
                   "labels": post.get("keywords", [])[:10]},
    )
    return {"id": resp["id"], "url": resp.get("url", "")}
