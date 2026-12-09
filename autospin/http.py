"""표준 라이브러리만 쓰는 작은 HTTP 헬퍼 (재시도 포함)."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request


class HttpError(Exception):
    def __init__(self, status: int, body: str, url: str):
        super().__init__(f"HTTP {status} {url}\n{body[:800]}")
        self.status, self.body, self.url = status, body, url


def request(method: str, url: str, *, params: dict | None = None, json_body=None,
            data: bytes | None = None, form: dict | None = None, headers: dict | None = None,
            timeout: int = 120, retries: int = 3):
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    headers = dict(headers or {})
    if json_body is not None:
        data = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
        headers.setdefault("Content-Type", "application/json")
    elif form is not None:
        data = urllib.parse.urlencode(form).encode("utf-8")
        headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
    headers.setdefault("User-Agent", "autospin/1.0")

    last: Exception | None = None
    for attempt in range(retries):
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read().decode("utf-8", "replace")
                ctype = resp.headers.get("Content-Type", "")
                return json.loads(body) if "json" in ctype and body else body
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            last = HttpError(e.code, body, url.split("?")[0])
            if e.code in (429, 500, 502, 503, 504, 529) and attempt < retries - 1:
                time.sleep(5 * (attempt + 1))
                continue
            raise last
        except (urllib.error.URLError, TimeoutError) as e:
            last = e
            if attempt < retries - 1:
                time.sleep(5 * (attempt + 1))
                continue
            raise
    raise last  # pragma: no cover
