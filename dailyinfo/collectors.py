"""공식 공개 데이터 수집기.

  청약   : 한국부동산원 청약홈 분양정보 (공공데이터포털, odcloud)   → DATA_GO_KR_KEY
  청년   : 한국고용정보원 온통청년 청년정책 API                       → YOUTH_API_KEY
  최저가 : 네이버 쇼핑 검색 API (하루 25,000회 무료)                 → NAVER_CLIENT_ID / NAVER_CLIENT_SECRET

※ 필드 이름은 각 기관 기술문서 기준입니다. 기관이 필드명을 바꾸면 여기만 고치면 됩니다.
DAILYINFO_DRY_RUN=1 이면 fixtures/ 의 샘플 데이터를 씁니다.
"""
from __future__ import annotations

import html
import json
import os
import re
from pathlib import Path

from . import http

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "fixtures"
DRY = bool(os.environ.get("DAILYINFO_DRY_RUN"))

ODCLOUD = "https://api.odcloud.kr/api/ApplyhomeInfoDetailSvc/v1"
YOUTH_URL = "https://www.youthcenter.go.kr/go/ythip/getPlcy"
NAVER_SHOP = "https://openapi.naver.com/v1/search/shop.json"


def _fixture(name: str):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def _key(name: str) -> str:
    v = os.environ.get(name, "")
    if not v:
        raise RuntimeError(f"GitHub Secret '{name}' 이(가) 없습니다")
    return v


# ---------------------------------------------------------------- 청약
def _odcloud_all(op: str, extra: dict | None = None, max_pages: int = 10) -> list[dict]:
    out, page = [], 1
    while page <= max_pages:
        params = {"page": page, "perPage": 200, "serviceKey": _key("DATA_GO_KR_KEY")} | (extra or {})
        resp = http.request("GET", f"{ODCLOUD}/{op}", params=params)
        rows = resp.get("data") or []
        out += rows
        if len(out) >= int(resp.get("matchCount") or resp.get("totalCount") or 0) or not rows:
            break
        page += 1
    return out


def fetch_cheongyak(since: str) -> tuple[list[dict], list[dict]]:
    """since: YYYY-MM-DD. (공고 목록, 주택형별 분양가) 반환."""
    if DRY:
        return _fixture("cheongyak.json"), _fixture("cheongyak_models.json")
    cond = {"cond[RCRIT_PBLANC_DE::GTE]": since}
    notices = _odcloud_all("getAPTLttotPblancDetail", cond)
    models = _odcloud_all("getAPTLttotPblancMdl", {})  # 주택형별 분양가는 공고번호로 연결
    ids = {str(n.get("HOUSE_MANAGE_NO")) for n in notices}
    return notices, [m for m in models if str(m.get("HOUSE_MANAGE_NO")) in ids]


# ---------------------------------------------------------------- 청년정책
def fetch_youth() -> list[dict]:
    if DRY:
        return _fixture("youth.json")
    out, page = [], 1
    while page <= 30:
        resp = http.request("GET", YOUTH_URL, params={
            "apiKeyNm": _key("YOUTH_API_KEY"), "pageNum": page, "pageSize": 100, "rtnType": "json"})
        result = (resp.get("result") or {}) if isinstance(resp, dict) else {}
        rows = result.get("youthPolicyList") or []
        out += rows
        total = int((result.get("pagging") or {}).get("totCount") or 0)
        if not rows or len(out) >= total:
            break
        page += 1
    return out


# ---------------------------------------------------------------- 최저가
def _clean(t: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", t or ""))


def fetch_lowest(item: dict) -> dict | None:
    """품목 하나의 오늘 최저가 (조건 맞는 판매처 중 가장 싼 곳)."""
    if DRY:
        rows = _fixture("prices.json").get(item["id"], [])
    elif not (os.environ.get("NAVER_CLIENT_ID") and os.environ.get("NAVER_CLIENT_SECRET")):
        return None  # 네이버 쇼핑 검색 API는 2026-07-31 종료 → 키 없으면 조용히 건너뜀 (참가격으로 교체 예정)
    else:
        resp = http.request("GET", NAVER_SHOP, params={"query": item["query"], "display": 100, "sort": "sim"},
                            headers={"X-Naver-Client-Id": _key("NAVER_CLIENT_ID"),
                                     "X-Naver-Client-Secret": _key("NAVER_CLIENT_SECRET")})
        rows = resp.get("items") or []
    best = None
    for r in rows:
        title = _clean(r.get("title", ""))
        price = int(r.get("lprice") or 0)
        if price < int(item.get("min_price", 0)):
            continue
        if not all(w.lower() in title.lower() for w in item.get("must", [])):
            continue
        if any(w.lower() in title.lower() for w in item.get("exclude", [])):
            continue
        if str(r.get("productType", "1")) not in ("1", "2", "3"):  # 중고·단종·판매예정 제외
            continue
        if not best or price < best["price"]:
            best = {"price": price, "title": title, "mall": r.get("mallName", ""),
                    "link": r.get("link", ""), "image": r.get("image", "")}
    return best


# ---------------------------------------------------------------- 정부24 혜택 (중앙+지자체 전체)
GOV24 = "https://api.odcloud.kr/api/gov24/v3/serviceList"


def fetch_benefits() -> list[dict]:
    """행정안전부_대한민국 공공서비스(혜택) 정보. 같은 DATA_GO_KR_KEY (활용신청은 따로)."""
    if DRY:
        return _fixture("benefits.json")
    out, page = [], 1
    while page <= 30:
        resp = http.request("GET", GOV24, params={"page": page, "perPage": 1000, "serviceKey": _key("DATA_GO_KR_KEY")})
        rows = resp.get("data") or []
        out += rows
        if not rows or len(out) >= int(resp.get("totalCount") or resp.get("matchCount") or 0):
            break
        page += 1
    return out
