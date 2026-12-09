from datetime import date
from dailyinfo import analyze

def test_price_signal_lowest():
    h = [{"date": f"d{i}", "price": 10000} for i in range(10)] + [{"date": "t", "price": 8800}]
    s = analyze.price_signal(h)
    assert s["verdict"] == "역대 최저가" and s["vs_avg_pct"] == -12.0

def test_youth_filters_closed_and_regions():
    rows = [{"plcyNo": "a", "plcyNm": "x", "zipCd": "11110,26110", "aplyYmd": "20261101 ~ 20261128"},
            {"plcyNo": "b", "plcyNm": "y", "aplyYmd": "20250101 ~ 20250301"}]
    out = analyze.youth(rows, date(2026, 11, 24))
    assert [p["id"] for p in out] == ["a"]
    assert out[0]["regions"] == ["서울", "부산"] and out[0]["status"] == "마감임박"

def test_cheongyak_status():
    n = [{"HOUSE_MANAGE_NO": "1", "HOUSE_NM": "t", "RCEPT_BGNDE": "2026-12-01", "RCEPT_ENDDE": "2026-12-03", "PARCPRC_ULS_AT": "Y"}]
    c = analyze.cheongyak(n, [], date(2026, 11, 24))[0]
    assert c["status"] == "접수예정" and c["dday"] == 7 and c["flags"]["price_cap"]

def test_money_format():
    assert analyze.fmt_money_man(52300) == "5억 2,300만원"

def test_region_split_and_benefits():
    assert analyze.split_agency("부산광역시 해운대구") == ("부산", "해운대구")
    assert analyze.split_agency("강원특별자치도") == ("강원", "")
    assert analyze.split_agency("보건복지부") == ("", "")
    rows = [{"서비스ID": "1", "서비스명": "a", "소관기관명": "부산광역시 수영구", "신청기한": "2026-11-30"},
            {"서비스ID": "2", "서비스명": "b", "소관기관명": "부산광역시", "신청기한": "2026-10-01"},
            {"서비스ID": "3", "서비스명": "c", "소관기관명": "보건복지부", "신청기한": "상시"}]
    out = analyze.benefits(rows, date(2026, 11, 24))
    assert [b["id"] for b in out] == ["1", "3"]
    assert out[0]["status"] == "마감임박" and out[0]["sgg"] == "수영구" and out[1]["sido"] == ""

def test_kakao_stage_and_send_day():
    from dailyinfo import notify
    dg = {"threads": ["a", "b", "c"], "regions": {s: ["x", "y", "z"] for s in analyze.SIDO_ORDER}}
    cfg = {"site": {"base_url": "https://e.com", "name": "오늘의 돈정보"}, "kakao": {"stage": 1}}
    out = notify.kakao_texts(cfg, date(2026, 11, 26), dg)  # 목요일
    assert "post_busan.txt" in out and "welcome.txt" in out and not any(k.startswith("send_") for k in out)
    cfg["kakao"] = {"stage": 2, "send_days": ["mon", "thu"]}
    out = notify.kakao_texts(cfg, date(2026, 11, 26), dg)
    assert out["send_busan.txt"].startswith("(광고)") and "수신거부" in out["send_busan.txt"]
    assert not any(k.startswith("send_") for k in notify.kakao_texts(cfg, date(2026, 11, 25), dg))  # 수요일

def test_push_messages_skip_empty_regions():
    from dailyinfo import notify
    dg = {"threads": ["📌 t\n- 청약A\n- 정책B", "💸\n- 라면 -12%"],
          "regions": {s: ["📍\n- 혜택X", "x"] if s == "부산" else ["📍 아무것도 없음", "없음"] for s in analyze.SIDO_ORDER}}
    cfg = {"site": {"base_url": "https://e.com"}, "webpush": {"include_prices": False}}
    msgs = notify.push_messages(cfg, date(2026, 11, 24), dg)
    tags = [m["tag"] for m in msgs]
    assert tags == ["national", "busan"]
    assert "라면" not in msgs[0]["body"] and msgs[1]["url"].endswith("/region/busan/")
