import json
from autospin import cli, kakao_me
from autospin.config import Account
from autospin.history import History


def test_data_topic_skips_used(tmp_path, monkeypatch):
    feed = {"부산": [{"source_id": "benefit:1", "category": "지원금", "priority": 90, "title": "A", "research": {"facts": []}},
                     {"source_id": "youth:2", "category": "청년정책", "priority": 80, "title": "B", "research": {"facts": []}}]}
    p = tmp_path / "feed.json"; p.write_text(json.dumps(feed, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(cli, "FEED_PATH", p)
    acc = Account(id="busan", name="x", persona="", categories=["부산 지원금", "부산 청년정책"], posts_per_day=1,
                  coupang=False, data_region="부산")
    h = History(tmp_path / "h.json"); h.add({"account": "busan", "category": "c", "title": "A", "source_id": "benefit:1"})
    topic, cat, research = cli._next_data_topic(acc, h, [], [])
    assert topic["source_id"] == "youth:2" and cat == "부산 청년정책"


def test_kakao_token_encrypted_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("KAKAO_TOKEN_PASS", "아무 긴 문장 테스트")
    monkeypatch.setattr(kakao_me, "TOKEN_FILE", tmp_path / "t.enc")
    kakao_me._save({"refresh_token": "SECRET123"})
    assert b"SECRET123" not in (tmp_path / "t.enc").read_bytes()
    assert kakao_me._load()["refresh_token"] == "SECRET123"


def test_national_rotation_avoids_same_region(tmp_path, monkeypatch):
    feed = {"전국": [{"source_id": "benefit:a", "category": "지원금", "priority": 90, "region": "서울", "title": "A", "research": {}},
                     {"source_id": "benefit:b", "category": "지원금", "priority": 85, "region": "대전", "title": "B", "research": {}}]}
    p = tmp_path / "feed.json"; p.write_text(json.dumps(feed, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(cli, "FEED_PATH", p)
    acc = Account(id="national", name="x", persona="", categories=["지원금", "청약"], posts_per_day=1, coupang=False, data_region="전국")
    h = History(tmp_path / "h.json")
    h.add({"account": "national", "category": "지원금", "title": "x", "region": "서울", "kind": "지원금", "source_id": "z"})
    topic, cat, _ = cli._next_data_topic(acc, h, [], [])
    assert topic["source_id"] == "benefit:b" and cat == "지원금"   # 어제 서울 글 → 오늘은 대전 먼저
