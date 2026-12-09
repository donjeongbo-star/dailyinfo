"""원본 데이터 → 사람이 바로 쓸 수 있는 정보로 가공 (규칙 기반, AI 추측 없음)."""
from __future__ import annotations

import re
from datetime import date, datetime
from statistics import mean

PYEONG = 3.305785

SIDO = {"11": "서울", "26": "부산", "27": "대구", "28": "인천", "29": "광주", "30": "대전", "31": "울산",
        "36": "세종", "41": "경기", "42": "강원", "51": "강원", "43": "충북", "44": "충남", "45": "전북",
        "52": "전북", "46": "전남", "47": "경북", "48": "경남", "50": "제주"}
SIDO_ORDER = ["서울", "경기", "인천", "부산", "대구", "광주", "대전", "울산", "세종",
              "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주"]


def _d(s) -> date | None:
    s = re.sub(r"[^0-9]", "", str(s or ""))[:8]
    try:
        return datetime.strptime(s, "%Y%m%d").date() if len(s) == 8 else None
    except ValueError:
        return None


def _won_man(v) -> int:
    try:
        return int(float(str(v).replace(",", "")))
    except (TypeError, ValueError):
        return 0


def fmt_money_man(man: int) -> str:
    """만원 단위 → '5억 2,300만원'."""
    if man <= 0:
        return "-"
    eok, rest = divmod(man, 10000)
    if eok and rest:
        return f"{eok}억 {rest:,}만원"
    return f"{eok}억원" if eok else f"{rest:,}만원"


# ================================================================ 청약
def cheongyak(notices: list[dict], models: list[dict], today: date) -> list[dict]:
    by_no: dict[str, list[dict]] = {}
    for m in models:
        by_no.setdefault(str(m.get("HOUSE_MANAGE_NO")), []).append(m)
    out = []
    for n in notices:
        no = str(n.get("HOUSE_MANAGE_NO") or n.get("PBLANC_NO") or "")
        if not no:
            continue
        sp_start = _d(n.get("SPSPLY_RCEPT_BGNDE"))
        first = _d(n.get("GNRL_RNK1_CRSPAREA_RCPTDE")) or _d(n.get("GNRL_RNK1_ETC_AREA_RCPTDE"))
        start = _d(n.get("RCEPT_BGNDE")) or sp_start or first
        end = _d(n.get("RCEPT_ENDDE")) or _d(n.get("GNRL_RNK2_ETC_AREA_RCPTDE")) or first or start
        if not start:
            continue
        status = "접수예정" if today < start else ("접수중" if end and today <= end else "마감")

        types = []
        for m in by_no.get(no, []):
            top = _won_man(m.get("LTTOT_TOP_AMOUNT"))
            area = float(m.get("SUPLY_AR") or 0)
            types.append({
                "type": str(m.get("HOUSE_TY", "")).strip(),
                "area": round(area, 2),
                "price_man": top,
                "per_pyeong_man": round(top / (area / PYEONG)) if top and area else 0,
                "households": int(m.get("SUPLY_HSHLDCO") or 0),
                "special": int(m.get("SPSPLY_HSHLDCO") or 0),
            })
        types.sort(key=lambda t: t["area"])
        prices = [t["price_man"] for t in types if t["price_man"]]
        ppy = [t["per_pyeong_man"] for t in types if t["per_pyeong_man"]]

        flags = {
            "speculative": str(n.get("SPECLT_RDN_EARTH_AT", "")).upper() == "Y",
            "adjusted": str(n.get("MDAT_TRGET_AREA_SECD", "")).upper() == "Y",
            "price_cap": str(n.get("PARCPRC_ULS_AT", "")).upper() == "Y",
        }
        total = int(n.get("TOT_SUPLY_HSHLDCO") or 0)
        points = []
        if flags["price_cap"]:
            points.append("분양가상한제 적용 단지: 주변 시세보다 분양가가 낮게 책정될 수 있지만, 전매제한·실거주 의무가 붙을 수 있어 공고문 확인이 필요해요.")
        if flags["speculative"]:
            points.append("투기과열지구: 1순위 자격·재당첨 제한이 까다로운 지역이에요. 내 청약통장 순위를 먼저 확인하세요.")
        elif flags["adjusted"]:
            points.append("조정대상지역: 1순위 요건(통장 가입기간·세대주 등)이 비규제지역보다 엄격해요.")
        else:
            points.append("비규제지역: 통장 가입기간 등 1순위 요건이 상대적으로 덜 까다로워요.")
        if sp_start:
            points.append(f"특별공급(신혼부부·생애최초·다자녀 등) 접수일: {sp_start:%m월 %d일}. 해당되면 일반공급보다 당첨 확률이 높을 수 있어요.")
        if total >= 1000:
            points.append(f"총 {total:,}세대 대단지: 공급 물량이 많아 상대적으로 기회가 넓은 편이에요.")
        elif 0 < total < 100:
            points.append(f"총 {total:,}세대 소규모 단지: 공급이 적어 경쟁이 몰릴 수 있어요.")
        if any(t["type"].lstrip("0").startswith("59") for t in types):
            points.append("59㎡(전용) 소형 타입 포함: 1~2인 가구·신혼부부 수요가 많은 타입이에요.")

        out.append({
            "id": no,
            "name": str(n.get("HOUSE_NM", "")).strip(),
            "address": str(n.get("HSSPLY_ADRES", "")).strip(),
            "region": str(n.get("SUBSCRPT_AREA_CODE_NM", "")).strip(),
            "kind": str(n.get("HOUSE_SECD_NM", "")).strip() or "APT",
            "announce": str(_d(n.get("RCRIT_PBLANC_DE")) or ""),
            "special_start": str(sp_start or ""),
            "first_rank": str(first or ""),
            "start": str(start), "end": str(end or ""),
            "winner": str(_d(n.get("PRZWNER_PRESNATN_DE")) or ""),
            "contract": f"{_d(n.get('CNTRCT_CNCLS_BGNDE')) or ''} ~ {_d(n.get('CNTRCT_CNCLS_ENDDE')) or ''}".strip(" ~"),
            "move_in": str(n.get("MVN_PREARNGE_YM", "")).strip(),
            "total": total,
            "url": str(n.get("PBLANC_URL", "")).strip(),
            "homepage": str(n.get("HMPG_ADRES", "")).strip(),
            "status": status,
            "dday": (start - today).days,
            "flags": flags,
            "types": types,
            "price_min": min(prices) if prices else 0,
            "price_max": max(prices) if prices else 0,
            "ppy_avg": round(mean(ppy)) if ppy else 0,
            "points": points,
        })
    out.sort(key=lambda x: ({"접수중": 0, "접수예정": 1, "마감": 2}[x["status"]], x["start"]))
    return out


# ================================================================ 청년정책
def _sidos(zip_cd: str) -> list[str]:
    codes = [c.strip() for c in str(zip_cd or "").split(",") if c.strip()]
    s = sorted({SIDO.get(c[:2], "") for c in codes} - {""}, key=SIDO_ORDER.index)
    return ["전국"] if not s or len(s) >= 15 else s


def _period(text: str) -> tuple[date | None, date | None]:
    ds = re.findall(r"(\d{4})[.\-/]?(\d{2})[.\-/]?(\d{2})", str(text or ""))
    vals = []
    for y, m, d in ds:
        try:
            vals.append(date(int(y), int(m), int(d)))
        except ValueError:
            pass
    if not vals:
        return None, None
    return vals[0], vals[-1]


def youth(rows: list[dict], today: date, closing_days: int = 7) -> list[dict]:
    out = []
    for r in rows:
        pid = str(r.get("plcyNo", "")).strip()
        if not pid:
            continue
        a_start, a_end = _period(r.get("aplyYmd"))
        if a_end and a_end < today:
            status = "마감"
        elif a_start and a_start > today:
            status = "예정"
        elif a_end and (a_end - today).days <= closing_days:
            status = "마감임박"
        elif a_end:
            status = "신청중"
        else:
            status = "상시"
        if status == "마감":
            continue

        def _age(v, default):
            try:
                n = int(str(v).strip())
                return n if 0 < n < 100 else default
            except ValueError:
                return default
        out.append({
            "id": pid,
            "name": str(r.get("plcyNm", "")).strip(),
            "summary": str(r.get("plcyExplnCn", "")).strip(),
            "support": str(r.get("plcySprtCn", "")).strip(),
            "category": str(r.get("lclsfNm", "")).strip() or "기타",
            "subcategory": str(r.get("mclsfNm", "")).strip(),
            "min_age": _age(r.get("sprtTrgtMinAge"), 0),
            "max_age": _age(r.get("sprtTrgtMaxAge"), 99),
            "regions": _sidos(r.get("zipCd")),
            "apply_start": str(a_start or ""), "apply_end": str(a_end or ""),
            "apply_text": str(r.get("aplyYmd", "")).strip() or "상시",
            "how": str(r.get("plcyAplyMthdCn", "")).strip(),
            "income": str(r.get("earnEtcCn", "")).strip(),
            "extra": str(r.get("addAplyQlfcCndCn", "")).strip(),
            "url": str(r.get("aplyUrlAddr", "")).strip() or str(r.get("refUrlAddr1", "")).strip(),
            "agency": str(r.get("sprvsnInstCdNm", "")).strip(),
            "status": status,
            "dleft": (a_end - today).days if a_end else None,
        })
    rank = {"마감임박": 0, "신청중": 1, "예정": 2, "상시": 3}
    out.sort(key=lambda x: (rank[x["status"]], x["dleft"] if x["dleft"] is not None else 9999))
    return out


# ================================================================ 최저가
def price_signal(history: list[dict]) -> dict:
    """history: [{date, price, ...}] 날짜순. 오늘 가격이 평소 대비 어떤지."""
    if not history:
        return {}
    today = history[-1]
    prices = [h["price"] for h in history]
    past = prices[:-1][-90:]
    sig = {"price": today["price"], "days": len(prices)}
    if past:
        avg = mean(past[-30:])
        low = min(past)
        sig.update({
            "avg30": round(avg),
            "low": low,
            "vs_avg_pct": round((today["price"] - avg) / avg * 100, 1),
            "vs_yesterday": today["price"] - past[-1],
            "is_lowest": today["price"] <= low,
        })
        if today["price"] <= low and len(past) >= 7:
            sig["verdict"] = "역대 최저가"
        elif sig["vs_avg_pct"] <= -5:
            sig["verdict"] = "지금 사기 좋음"
        elif sig["vs_avg_pct"] >= 5:
            sig["verdict"] = "평소보다 비쌈"
        else:
            sig["verdict"] = "평소 수준"
    else:
        sig["verdict"] = "기록 시작"
    return sig


# ================================================================ 지역
SIDO_SLUG = {"서울": "seoul", "부산": "busan", "대구": "daegu", "인천": "incheon", "광주": "gwangju",
             "대전": "daejeon", "울산": "ulsan", "세종": "sejong", "경기": "gyeonggi", "강원": "gangwon",
             "충북": "chungbuk", "충남": "chungnam", "전북": "jeonbuk", "전남": "jeonnam", "경북": "gyeongbuk",
             "경남": "gyeongnam", "제주": "jeju"}
_SIDO_FULL = [("서울", "서울"), ("부산", "부산"), ("대구", "대구"), ("인천", "인천"), ("광주", "광주"),
              ("대전", "대전"), ("울산", "울산"), ("세종", "세종"), ("경기", "경기"), ("강원", "강원"),
              ("충청북", "충북"), ("충북", "충북"), ("충청남", "충남"), ("충남", "충남"),
              ("전라북", "전북"), ("전북", "전북"), ("전라남", "전남"), ("전남", "전남"),
              ("경상북", "경북"), ("경북", "경북"), ("경상남", "경남"), ("경남", "경남"), ("제주", "제주")]


def norm_sido(text: str) -> str:
    t = str(text or "").strip()
    for key, short in _SIDO_FULL:
        if t.startswith(key):
            return short
    return ""


def split_agency(name: str) -> tuple[str, str]:
    """'부산광역시 해운대구' → ('부산', '해운대구'), '부산광역시' → ('부산', ''), '보건복지부' → ('', '')."""
    parts = str(name or "").split()
    sido = norm_sido(parts[0]) if parts else ""
    if not sido:
        return "", ""
    sgg = parts[1] if len(parts) > 1 and re.search(r"(시|군|구)$", parts[1]) else ""
    return sido, sgg


def benefits(rows: list[dict], today: date) -> list[dict]:
    out = []
    for r in rows:
        sid = str(r.get("서비스ID", "")).strip()
        name = str(r.get("서비스명", "")).strip()
        if not sid or not name:
            continue
        agency = str(r.get("소관기관명", "")).strip()
        sido, sgg = split_agency(agency)
        dl_text = str(r.get("신청기한", "")).strip() or "상시"
        _, dl = _period(dl_text)
        if dl and dl < today:
            continue
        status = "상시" if not dl else ("마감임박" if (dl - today).days <= 14 else "신청중")
        reg = _d(r.get("등록일시"))
        out.append({
            "id": sid, "name": name,
            "purpose": str(r.get("서비스목적요약", "")).strip(),
            "target": str(r.get("지원대상", "")).strip(),
            "criteria": str(r.get("선정기준", "")).strip(),
            "content": str(r.get("지원내용", "")).strip(),
            "how": str(r.get("신청방법", "")).strip(),
            "deadline": dl_text, "dleft": (dl - today).days if dl else None, "status": status,
            "kind": str(r.get("지원유형", "")).strip(),
            "field": str(r.get("서비스분야", "")).strip() or "기타",
            "user": str(r.get("사용자구분", "")).strip(),
            "agency": agency, "dept": str(r.get("부서명", "")).strip(),
            "phone": str(r.get("전화문의", "")).strip(),
            "url": str(r.get("상세조회URL", "")).strip(),
            "sido": sido, "sgg": sgg,
            "new": bool(reg and (today - reg).days <= 14),
            "views": int(str(r.get("조회수", 0) or 0).replace(",", "") or 0),
        })
    rank = {"마감임박": 0, "신청중": 1, "상시": 2}
    out.sort(key=lambda b: (rank[b["status"]], b["dleft"] if b["dleft"] is not None else 9999, -b["views"]))
    return out


def cy_sido(c: dict) -> str:
    return norm_sido(c.get("region")) or norm_sido(c.get("address"))
