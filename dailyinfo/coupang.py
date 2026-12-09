"""쿠팡 파트너스 Open API: 상품 검색 → 파트너스 링크 + 의무 고지문."""
from __future__ import annotations

import hashlib
import hmac
import html
import os
import time
import urllib.parse

from . import http

DOMAIN = "https://api-gateway.coupang.com"
SEARCH_PATH = "/v2/providers/affiliate_open_api/apis/openapi/v1/products/search"


def _auth_header(method: str, path: str, query: str, access: str, secret_key: str) -> str:
    signed_date = time.strftime("%y%m%dT%H%M%SZ", time.gmtime())
    message = signed_date + method + path + query
    signature = hmac.new(secret_key.encode(), message.encode(), hashlib.sha256).hexdigest()
    return f"CEA algorithm=HmacSHA256, access-key={access}, signed-date={signed_date}, signature={signature}"


def search(keyword: str, limit: int = 3) -> list[dict]:
    access = os.environ.get("COUPANG_ACCESS_KEY", "")
    secret_key = os.environ.get("COUPANG_SECRET_KEY", "")
    if os.environ.get("DAILYINFO_DRY_RUN") or not (access and secret_key):
        if not os.environ.get("DAILYINFO_DRY_RUN"):
            print("  · 쿠팡 키가 없어 상품 링크를 건너뜁니다")
            return []
        return [{"name": f"[테스트] {keyword} 상품 {i}", "price": 19900 + i * 1000,
                 "url": "https://link.coupang.com/a/TEST", "image": ""} for i in range(1, limit + 1)]
    query = urllib.parse.urlencode({"keyword": keyword, "limit": limit})
    headers = {"Authorization": _auth_header("GET", SEARCH_PATH, query, access, secret_key)}
    resp = http.request("GET", f"{DOMAIN}{SEARCH_PATH}?{query}", headers=headers)
    items = (resp.get("data") or {}).get("productData") or []
    return [{"name": p.get("productName", ""), "price": p.get("productPrice"),
             "url": p.get("productUrl", ""), "image": p.get("productImage", "")} for p in items[:limit]]


def block_html(products: list[dict], disclosure: str) -> str:
    """블로그 본문 하단에 붙일 상품 박스 + 고지문 (고지문은 공정위 지침상 눈에 띄게)."""
    if not products:
        return ""
    rows = []
    for p in products:
        price = f"{int(p['price']):,}원" if p.get("price") else ""
        img = f'<img src="{html.escape(p["image"])}" alt="" width="120" style="vertical-align:middle"> ' if p.get("image") else ""
        rows.append(f'<li>{img}<a href="{html.escape(p["url"])}" target="_blank" rel="sponsored nofollow noopener">'
                    f'{html.escape(p["name"])}</a> {price}</li>')
    return (f'<hr><h3>함께 보면 좋은 상품</h3><ul>{"".join(rows)}</ul>'
            f'<p style="font-size:0.9em;color:#666;border:1px solid #ddd;padding:8px">{html.escape(disclosure)}</p>')


def disclosure_top(disclosure: str) -> str:
    """글 맨 위에도 짧게 고지 (본문 끝에만 두면 '눈에 띄지 않음'으로 볼 수 있음)."""
    return f'<p style="font-size:0.85em;color:#666">※ {html.escape(disclosure)}</p>'
