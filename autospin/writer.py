"""Claude API로 수익형 콘텐츠 생성.

흐름: 주제 기획(시즌·검색의도·경쟁도) → 웹 리서치(사실 확인) → 원문 작성
      → 편집장 검수(점수·위험요소) → 기준 미달 시 1회 재작성 → 플랫폼별 스핀
"""
from __future__ import annotations

import json
import os
import random
import re
from datetime import date

from . import http
from .config import Account

API_URL = "https://api.anthropic.com/v1/messages"

MONETIZE_GUIDE = """[수익 구조 이해]
- 애드센스: 체류시간·페이지뷰가 수익. 검색 1페이지에 들어야 의미가 있다.
- 쿠팡 파트너스: '구매 직전' 검색어(추천, 비교, 순위, 가성비, 후기)에서 전환된다. 정보성 글에 억지 상품은 신뢰만 깎는다.
- 작은 블로그는 토스·KB·언론사가 장악한 큰 키워드(예: '연말정산')로는 못 이긴다.
  → 세부 상황형 롱테일(예: '중도입사자 연말정산 전 직장 원천징수영수증 없을 때')을 노린다.
- 검색 피크 2~4주 전에 발행해야 피크 때 노출된다."""


class WriterError(Exception):
    pass


def _extract_json(text: str):
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    starts = [i for i in (text.find("{"), text.find("[")) if i >= 0]
    end = max(text.rfind("}"), text.rfind("]"))
    if not starts or end < 0:
        raise WriterError(f"AI 응답에서 JSON을 찾지 못했습니다:\n{text[:500]}")
    return json.loads(text[min(starts):end + 1])


class ClaudeWriter:
    def __init__(self, model: str, api_key: str | None = None, today: date | None = None):
        self.model = model
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY", "")
        self.today = today or date.today()
        if not self.api_key:
            raise WriterError("ANTHROPIC_API_KEY 시크릿이 없습니다")

    def _ask(self, system: str, prompt: str, max_tokens: int = 8000, web_search: int = 0):
        body = {
            "model": self.model, "max_tokens": max_tokens, "system": system,
            "messages": [{"role": "user", "content": prompt}],
        }
        if web_search:
            body["tools"] = [{"type": "web_search_20250305", "name": "web_search", "max_uses": web_search,
                              "user_location": {"type": "approximate", "country": "KR", "timezone": "Asia/Seoul"}}]
        resp = http.request("POST", API_URL, headers={
            "x-api-key": self.api_key, "anthropic-version": "2023-06-01"}, json_body=body, timeout=600)
        text = "".join(b.get("text", "") for b in resp.get("content", []) if b.get("type") == "text")
        try:
            return _extract_json(text)
        except json.JSONDecodeError as e:
            raise WriterError(f"AI가 잘못된 JSON을 보냈습니다: {e}\n{text[:500]}") from e

    def _today(self) -> str:
        return f"오늘은 {self.today.isoformat()} 이다."

    # ---------- 1) 주제 기획 ----------
    def topics(self, account: Account, category: str, recent_titles: list[str], n: int = 8) -> list[dict]:
        system = ("너는 한국 블로그 수익화 10년차 콘텐츠 전략가다. 돈이 되는 주제만 고른다. "
                  f"{self._today()} 반드시 JSON만 출력한다.\n{MONETIZE_GUIDE}")
        prompt = f"""계정: {account.name} / 페르소나: {account.persona}
카테고리: {category}
이 계정이 이미 쓴 글(겹치거나 비슷하면 안 됨): {json.dumps(recent_titles[-80:], ensure_ascii=False)}

웹 검색으로 지금 시점에 '{category}' 관련해 사람들이 찾는 것(마감 임박 제도, 새로 바뀐 것, 계절 수요, 신제품)을 확인한 뒤,
'{category}' 안에서만 새 글 주제 {n}개를 제안하고 수익 기대치 순으로 정렬해라.
- 오늘부터 2~4주 뒤 검색 피크가 오는 주제를 우선
- 대형 사이트가 장악한 큰 키워드 대신 구체적 상황의 롱테일 검색어
- 폐지·종료된 제도는 '종료됐으니 대신 이것' 형태가 아니면 금지
- 낚시·과장 금지
출력: [{{"title": "글 제목(검색어 앞쪽 배치, 32자 이내)", "keyword": "핵심 롱테일 검색어",
        "intent": "정보|비교|구매", "season_peak": "검색 피크 시기", "competition": "상|중|하",
        "monetization": "애드센스|쿠팡|둘다", "value_score": 0~100, "angle": "상위 글과 다른 차별점"}}]"""
        data = self._ask(system, prompt, 4000, web_search=3)
        topics = [t for t in data if isinstance(t, dict) and t.get("title")]
        return sorted(topics, key=lambda t: -int(t.get("value_score", 0) or 0))

    # ---------- 2) 리서치 ----------
    def research(self, topic: dict, category: str) -> dict:
        system = (f"너는 팩트체커다. {self._today()} 공식 출처(정부·공공기관·제조사) 우선으로 검색해 "
                  "최신 사실만 정리한다. 확인 못 한 것은 '미확인'으로 적는다. 반드시 JSON만 출력한다.")
        prompt = f"""주제: {topic['title']} (카테고리: {category}, 검색어: {topic.get('keyword', '')})

이 글을 쓰는 데 필요한 사실을 웹 검색으로 확인해라: 금액·기간·대상·조건·신청방법·제품 사양/가격대·최근 변경점.
경쟁 상위 글들이 공통으로 다루는 것과 빠뜨린 것도 정리해라.
출력: {{"facts": [{{"fact": "사실 한 문장", "source": "출처 URL", "as_of": "기준일"}}],
        "outdated_warnings": ["흔히 퍼진 옛날 정보"], "competitor_gaps": ["상위 글이 안 다룬 것"],
        "official_links": [{{"name": "기관/페이지 이름", "url": "URL"}}], "product_keywords": ["구매의도 상품 검색어(없으면 빈 배열)"]}}"""
        return self._ask(system, prompt, 6000, web_search=6)

    # ---------- 3) 원문 ----------
    def article(self, account: Account, category: str, topic: dict, min_chars: int,
                research: dict | None = None, feedback: str = "") -> dict:
        system = (f"너는 '{account.name}' 블로그의 필자다. 페르소나: {account.persona}. {self._today()}\n"
                  "독자는 휴대폰으로 검색해서 들어와 0.5초 만에 '내가 찾는 답이 있나'를 훑는다. 첫 화면에 답이 없으면 뒤로 간다. "
                  "리서치에 없는 숫자·날짜·금액은 절대 만들지 않는다. 반드시 JSON만 출력한다.\n" + MONETIZE_GUIDE)
        prompt = f"""카테고리: {category}
주제: {json.dumps(topic, ensure_ascii=False)}
리서치 결과(이것만 사실로 사용): {json.dumps(research or {}, ensure_ascii=False)[:12000]}
{('이전 원고에 대한 편집장 지적(반드시 반영): ' + feedback) if feedback else ''}

[제목] 핵심 검색어를 맨 앞에 + 구체적 숫자/마감/대상 + 괄호 보조어. 32자 이내.
  좋은 예: "에너지바우처 금액·대상 30초 확인 (2026, 12월 31일 마감)"
  나쁜 예: "2026 정부지원금 총정리" (범위가 넓어 새 블로그는 못 이김)

[본문 구조 — 이 순서 그대로]
1. 첫 문단 2~3문장 안에 결론: 누가, 얼마, 언제까지. 인사말·날씨·제목 반복 서론 금지.
2. '결론부터' 요약 박스(ul 4~5줄)
3. h2 소제목은 검색자가 실제로 묻는 '질문형'으로 4~6개
   (예: "우리 집도 받을 수 있나요?", "얼마 받나요?", "어디서 신청하나요?", "부모님 대신 신청해도 되나요?", "이런 경우는 못 받아요")
   각 h2 바로 아래 첫 문장은 질문에 대한 '한 줄 답'(주어·숫자 포함, 그 문장만 떼어 읽어도 이해되게)
   → 네이버 AI 브리핑·구글 요약이 그대로 인용하기 좋은 형태
3-1. '상황별로 보면' 표 1개: 독자 유형(예: 혼자 사는 어르신 / 아기 있는 집 / 장애인 가족 / 다자녀)별 해당 여부·금액·주의점
     → 정보를 나열하지 말고 '그래서 우리 집은?'으로 해석해 주는 것이 다른 글과의 차이
4. 다른 글과 다른 점 1개 이상: 인터넷에 도는 틀린 정보 바로잡기, 자주 놓치는 조건, 최근 바뀐 점
   (리서치의 outdated_warnings·competitor_gaps 활용, 없으면 데이터에서 헷갈리기 쉬운 조건을 짚기)
5. '예를 들어 ~라면' 실제 상황 계산 예시 1개 이상
6. 조건·금액이 2개 이상이면 table
7. 자주 묻는 질문 h2 + Q/A 3~5개
8. 마무리: 체크리스트 + "주변에 해당될 분께 공유" 한 줄
9. 맨 끝 작은 글씨로 기준일과 출처 기관명

[말투] 딱딱한 안내문 말고, 옆집 언니·형이 카톡으로 알려주듯 따뜻하게.
- 첫 문장은 독자 마음을 한 번 짚고(예: "관리비 고지서 보고 한숨 쉬셨다면, 이건 꼭 보세요") 바로 결론으로
- '~거든요', '~더라고요', '~해 두세요' 같은 말 끝을 섞어 리듬 있게. 같은 말 끝 3번 연속 금지
- 섹션마다 넘어가는 한 줄(예: "그럼 제일 궁금한 금액부터 볼게요")
- 표·목록만 이어 붙이지 말고 앞뒤에 사람 말로 한 줄씩
- 블로그 본문 이모지는 소제목에 쓰지 말고 본문에 2~3개까지만

[그림] 본문 중간에 아래 자리표시를 그대로 넣어라(카드뉴스 이미지가 자동으로 들어감, 해당 내용이 없으면 생략):
  [[그림:cover]] 첫 문단 바로 뒤 / [[그림:table]] 금액 표 근처 / [[그림:number]] 사례 계산 근처
  [[그림:warning]] 틀린 정보 바로잡는 곳 / [[그림:check]] 체크리스트 바로 앞

[문장 규칙] 한 문단 3문장 이내, 문장은 짧게, '~해요'체. 핵심 숫자·마감은 strong.
직접 해봤다·다녀왔다 같은 지어낸 경험담 금지(대신 '헷갈리기 쉬운 지점', '자주 묻는 질문'으로 해석을 보탤 것).
맨 위에 '(YYYY년 M월 D일 업데이트)' 한 줄.
'무조건/100%/역대급/놓치면 후회' 같은 과장 금지. 기준일 있는 정보엔 '(YYYY년 M월 기준)'.
HTML: h2, h3, p, ul, ol, li, strong, table, thead, tbody, tr, th, td, a 만. h1 금지. 공백 제외 {min_chars}자 이상.
상품 추천이 독자에게 실제로 도움이 되는 '구매/비교' 의도일 때만 coupang_keyword, 아니면 빈 문자열.
출력:
{{"title": "...", "keywords": ["태그 5~10개"], "meta_description": "검색 설명 80~120자, 결론 포함",
  "blog_html": "...", "coupang_keyword": "", "image_alt": "대표 이미지 설명"}}"""
        data = self._ask(system, prompt, 16000)
        for k in ("title", "blog_html"):
            if not data.get(k):
                raise WriterError(f"AI 응답에 '{k}' 가 없습니다")
        return data

    # ---------- 4) 편집장 검수 ----------
    def review(self, account: Account, category: str, topic: dict, art: dict, research: dict | None) -> dict:
        plain = re.sub(r"<[^>]+>", " ", art["blog_html"])
        system = (f"너는 이 글을 쓰지 않은 외부 편집장 겸 SEO 심사위원이다. {self._today()} "
                  "AI가 쓴 글은 평균 70점대라는 전제로 깎으면서 본다. 근거 없이 점수를 올리지 않는다. 반드시 JSON만 출력한다.\n"
                  "[점수 기준] 95+: 네이버·구글 1위 글보다 확실히 낫다 / 90: 1페이지 상위권과 대등, 고칠 곳 거의 없음 / "
                  "80: 쓸 만하지만 상위 글보다 약한 부분이 분명함 / 70: 흔한 정보 나열, AI 티 남 / 60 이하: 틀린 정보·얕음\n"
                  "[감점 필수] 리서치에 없는 숫자·날짜 1개당 accuracy -10, 종료된 제도를 현재처럼 쓰면 accuracy 최대 50, "
                  "'무조건/100%/역대급' 등 과장·투자 단정은 compliance 최대 60, 구체 예시 없음 usefulness -10, "
                  "FAQ 없음 seo -10, 한 문단 5문장 이상 readability -5, 인사말·제목 반복 서론 readability -10, "
                  "다른 글과 다른 점(틀린 정보 바로잡기·놓치기 쉬운 조건)이 없으면 usefulness -10")
        prompt = f"""카테고리: {category} / 핵심 검색어: {topic.get('keyword', '')}
리서치: {json.dumps(research or {}, ensure_ascii=False)[:8000]}
제목: {art['title']}
본문: {re.sub(r'\s+', ' ', plain)[:12000]}

채점(각 0~100)과 위험 요소를 내라.
- accuracy: 리서치와 다른 숫자/날짜, 리서치에 없는 단정, 종료된 제도를 현재처럼 쓴 곳
- usefulness: 독자가 읽고 바로 행동할 수 있는가, 상위 글보다 나은가
- seo: 제목·첫 문단 검색어, 소제목 구성, FAQ, 분량
- readability: 문단 길이, 표/목록 활용, AI 티(상투적 문장 반복), 첫 2~3문장에 결론이 있는가(없으면 -15), 소제목이 질문형인가
- compliance: 과장광고, 의료·투자 단정, 광고 고지 누락
risks에는 '사람이 꼭 확인해야 할 문장'을 원문 그대로 적어라(없으면 빈 배열).
출력: {{"scores": {{"accuracy": 0, "usefulness": 0, "seo": 0, "readability": 0, "compliance": 0}},
        "score": 0, "risks": ["..."], "feedback": "재작성 시 고칠 점을 구체적으로"}}
각 항목 점수마다 왜 그 점수인지 feedback에 근거를 쓰고, 90점 미만 항목은 90점이 되려면 무엇을 고쳐야 하는지 구체적으로 써라."""
        r = self._ask(system, prompt, 3000)
        r["score"] = int(r.get("score", 0) or 0)
        r.setdefault("risks", [])
        return r

    # ---------- 5) 스핀 ----------
    def spins(self, account: Account, article: dict, channels: list[str]) -> dict:
        plain = re.sub(r"<[^>]+>", " ", article["blog_html"])
        plain = re.sub(r"\s+", " ", plain)[:9000]
        want = {}
        if "threads" in channels:
            want["threads"] = ('["본글(280자 이내, 피드에서 잘리지 않게): 첫 줄은 이메일 제목처럼 — 대상이 바로 알아채는 상황 + 구체 숫자. '
                               '대화하듯 1인칭 말투(\'이거 은근 많이 헷갈리는데\'), 뉴스 공지체 금지, 링크 금지, 결론은 반만", '
                               '"댓글1: 핵심 조건·금액 3~4줄(✔ 목록) + 흔한 오해 1줄", '
                               '"댓글2: 신청 방법 한 줄 + 원문 링크 자리 {LINK} + 실제로 답할 수 있는 질문 하나로 끝내기 '
                               '(예: \'부모님 댁 상황 남겨주시면 해당되는지 같이 볼게요\'). \'댓글 달아줘·태그해줘\' 같은 낚시 문구 금지"]')
            want["threads_topic"] = '"쓰레드 주제 태그 1개 (예: 정부지원금)"'
        if "instagram" in channels:
            want["instagram"] = """{"caption": "첫 줄 후킹(마감·숫자), 핵심 3줄, '저장해두고 부모님께 공유' 유도, 마지막 줄 '자세한 내용은 프로필 링크' (600자 이내)",
 "hashtags": ["검색량 있는 해시태그 12개, # 없이, 대형+중형 섞기"],
 "slides": [슬라이드 8~10장. 각 장은 아래 type 중 하나의 JSON]
}
슬라이드 type 규칙 (조회수·저장 잘 나오는 카드뉴스 패턴):
 1장 {"type":"cover","badge":"D-○○ · ○월 ○일 마감 (마감 있을 때만)","title":"20자 이내, 궁금증만 열고 답은 주지 말 것, 핵심 1~2단어 **강조**","sub":"공감 한 줄"}
 2장 {"type":"hook","title":"'이 중 N개 해당하면 대상일 수 있어요' 처럼 그 자체로 후킹되는 문장","items":["해당 조건 3개"]}  ← 안 넘긴 사람에게 2장이 다시 노출되므로 단독으로도 멈추게
 3~8장: 한 장에 포인트 하나, 장당 40단어 이내, **강조**는 1~2곳
   {"type":"point","title":"질문형/단정형 제목","body":"2~4줄"}
   {"type":"table","title":"...","rows":[["항목","값"],...4개 이내],"note":"한 줄"}   ← 금액·대상이 여러 개일 때
   {"type":"number","label":"'○○라면' 상황","big":"금액/숫자 하나","body":"한 줄 설명"}  ← 실제 사례 계산
   {"type":"warning","title":"흔한 오해/틀린 정보","body":"바로잡는 내용"}
   {"type":"check","title":"○월 ○일 전 체크리스트","items":["4개 이내"]}
 마지막 장 {"type":"cta","title":"저장하고 **부모님/친구 단톡방**에 보내기 처럼 공유 대상을 구체적으로","body":"문의처 한 줄 + 계정 안내 한 줄"}
 카드 안에는 이모지를 쓰지 말 것(폰트에서 깨짐). 숫자·금액은 리서치에 있는 것만."""
        if "naver" in channels:
            want["naver_html"] = ('"네이버 블로그용 HTML. 정보는 같되 문장·소제목·순서를 완전히 새로 써서 유사문서 회피. '
                                  '첫 문단에 결론(AI 브리핑 인용용 한 문장), 소제목은 질문형 + 이모지 1개, 각 소제목 아래 첫 문장은 한 줄 답, '
                                  '네이버 톤(구어체, 짧은 문단, 줄바꿈 많이), 상황별 해석 1개, 지어낸 경험담 금지, '
                                  '마지막은 \'부모님 댁 상황 댓글로 남겨주시면 같이 확인해 드릴게요\' 같은 실제 대화형 마무리. '
                                  '블로그와 같은 [[그림:종류]] 자리표시를 알맞은 위치에 넣을 것"')
        if not want:
            return {}
        system = (f"너는 '{account.name}'의 SNS 담당자다. 같은 정보를 각 플랫폼에서 저장·공유가 잘 되는 문법으로 다시 쓴다. "
                  "과장·낚시 금지, 원문에 없는 숫자 금지. 반드시 JSON만 출력한다.")
        prompt = f"""원본 제목: {article['title']}
원본 내용: {plain}

아래 키만 가진 JSON을 출력해라:
{{{', '.join(f'"{k}": {v}' for k, v in want.items())}}}"""
        return self._ask(system, prompt, 10000)


GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class GeminiWriter(ClaudeWriter):
    """구글 Gemini 무료 등급으로 같은 글쓰기 흐름을 실행 (프롬프트·채점 기준은 Claude와 동일).
    무료 등급은 분당 요청 수가 적어서 호출 사이에 쉬고, 429가 오면 기다렸다 다시 시도한다."""

    MIN_GAP = 13  # 초 — 분당 5회 이하

    def __init__(self, model: str = "", api_key: str | None = None, today: date | None = None):
        self.model = model or os.environ.get("GEMINI_MODEL", "gemini-3.5-flash")
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY", "")
        self.today = today or date.today()
        self._last = 0.0
        if not self.api_key:
            raise WriterError("GEMINI_API_KEY 시크릿이 없습니다")

    def _call(self, body: dict) -> dict:
        import time
        from .http import HttpError
        for attempt in range(5):
            wait = self.MIN_GAP - (time.time() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.time()
            try:
                return http.request("POST", GEMINI_URL.format(model=self.model),
                                    headers={"x-goog-api-key": self.api_key}, json_body=body, timeout=600, retries=1)
            except HttpError as e:
                if e.status in (429, 500, 503) and attempt < 4:
                    print(f"  · Gemini {e.status} → {30 * (attempt + 1)}초 쉬고 다시")
                    time.sleep(30 * (attempt + 1))
                    continue
                raise WriterError(f"Gemini 오류 {e.status}: {e.body[:300]}") from e
        raise WriterError("Gemini 재시도 초과")

    def _ask(self, system: str, prompt: str, max_tokens: int = 8000, web_search: int = 0):
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            # 생각(thinking) 토큰도 출력 한도에 들어가서 넉넉히
            "generationConfig": {"maxOutputTokens": max(16000, max_tokens * 2), "responseMimeType": "application/json"},
        }
        resp = self._call(body)
        cands = resp.get("candidates") or []
        if not cands:
            raise WriterError(f"Gemini 응답이 비었습니다: {str(resp)[:300]}")
        parts = (cands[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        self.usage = resp.get("usageMetadata", {})
        try:
            return _extract_json(text)
        except json.JSONDecodeError as e:
            raise WriterError(f"AI가 잘못된 JSON을 보냈습니다: {e}\n{text[:500]}") from e


class MockWriter:
    """API 키 없이 흐름을 시험하는 가짜 작가 (드라이런용)."""

    def __init__(self, *_, **__):
        pass

    def topics(self, account, category, recent_titles, n=8):
        words = ["겨울철", "월급날", "이사 전", "신혼부부", "사회초년생", "주말", "명절", "새해", "퇴근 후", "1인가구"]
        return [{"title": f"{random.choice(words)} {category} {random.choice(words)} 방법 #{random.randint(100, 999)}",
                 "keyword": f"{category} 방법", "intent": "정보", "value_score": random.randint(50, 90),
                 "angle": "실제 경험 기반"} for _ in range(n)]

    def research(self, topic, category):
        return {"facts": [{"fact": "테스트 사실", "source": "https://www.gov.kr", "as_of": "2026-11"}],
                "official_links": [{"name": "정부24", "url": "https://www.gov.kr"}], "product_keywords": []}

    def article(self, account, category, topic, min_chars, research=None, feedback=""):
        body = "<p>결론 문단</p>[[그림:cover]]" + "".join(f"<h2>소제목 {i}</h2><p>{category} 관련 설명 문단입니다. " * 3 + "</p>" for i in range(1, 6)) + "[[그림:table]][[그림:check]][[그림:number]]"
        return {"title": topic["title"], "keywords": [category, "꿀팁"], "meta_description": "테스트 설명",
                "blog_html": body, "coupang_keyword": f"{category} 추천템" if topic.get("intent") != "정보" else ""}

    def review(self, account, category, topic, art, research):
        s = random.choice([65, 74, 83, 88, 93, 95])
        return {"scores": {k: s for k in ("accuracy", "usefulness", "seo", "readability", "compliance")},
                "risks": [] if s >= 88 else ["'신청 기한은 12월 31일' 확인 필요"], "feedback": "FAQ를 보강할 것"}

    def spins(self, account, article, channels):
        return {
            "threads": [f"{article['title']} 정리해봤어요 🧵", "핵심만 3줄 요약하면...", "자세한 건 여기 👉 {LINK}"],
            "instagram": {"caption": f"{article['title']}\n\n자세한 내용은 프로필 링크",
                          "hashtags": ["꿀팁", "정보공유", account.categories[0]],
                          "slides": [{"type": "cover", "badge": "D-7 마감", "title": article["title"][:20], "sub": "모르면 손해"},
                                     {"type": "hook", "title": "이 중 **2개** 해당하면 대상", "items": ["조건 A", "조건 B", "조건 C"]},
                                     {"type": "point", "title": "조건은 **2개**", "body": "핵심 내용을 짧게 정리한 카드입니다."},
                                     {"type": "table", "title": "얼마 받나", "rows": [["1인", "10만원"], ["2인", "20만원"]]},
                                     {"type": "warning", "title": "흔한 오해", "body": "바로잡기"},
                                     {"type": "check", "title": "체크리스트", "items": ["하나", "둘"]},
                                     {"type": "cta", "title": "저장하고 **단톡방**에 보내기", "body": "문의 000"}]},
            "naver_html": "<p>안녕하세요 😊 오늘은 " + article["title"] + " 이야기를 해볼게요.</p>[[그림:cover]]<p>본문</p>[[그림:table]]",
        }


def make_writer(model: str, today: date | None = None, provider: str = "", drafts_date: str = ""):
    """provider: drafts | gemini | claude | (빈칸이면 자동)
    자동 순서: ① Claude 예약 작업이 써 둔 글(drafts/<날짜>) ② Gemini 무료 키 ③ Claude API 키."""
    provider = (provider or os.environ.get("AI_PROVIDER", "")).lower()
    if drafts_date and provider in ("", "drafts"):
        from .drafts import DraftWriter, finals
        if finals(drafts_date):
            return DraftWriter(drafts_date)
        if provider == "drafts":
            raise WriterError(f"drafts/{drafts_date} 에 완성된 글이 없습니다")
        print("  · Claude 예약 작업 글이 없어 예비 AI로 씁니다")
    if os.environ.get("AUTOSPIN_DRY_RUN"):
        return MockWriter()
    if not provider:
        provider = "gemini" if os.environ.get("GEMINI_API_KEY") else "claude"
    if provider == "gemini":
        return GeminiWriter(today=today)
    return ClaudeWriter(model, today=today)
