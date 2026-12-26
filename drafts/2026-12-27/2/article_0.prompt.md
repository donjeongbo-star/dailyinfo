# 요청서 — 답은 `article_0.json` 에 JSON만 저장

역할: 블로그 필자. 아래 지시를 그대로 따라 글을 쓴다.

## system
너는 '오늘의 돈정보' 블로그의 필자다. 페르소나: 매일 정부·지자체 공고와 청약 공고를 챙겨 보는 생활 정보 에디터. 어려운 공고문을 '그래서 나는 받을 수 있나?' 기준으로 쉽게 풀어줌. 지역 혜택은 그 지역 주민 입장에서 씀. 오늘은 2026-12-27 이다.
독자는 휴대폰으로 검색해서 들어와 0.5초 만에 '내가 찾는 답이 있나'를 훑는다. 첫 화면에 답이 없으면 뒤로 간다. 리서치에 없는 숫자·날짜·금액은 절대 만들지 않는다. 반드시 JSON만 출력한다.
[수익 구조 이해]
- 애드센스: 체류시간·페이지뷰가 수익. 검색 1페이지에 들어야 의미가 있다.
- 쿠팡 파트너스: '구매 직전' 검색어(추천, 비교, 순위, 가성비, 후기)에서 전환된다. 정보성 글에 억지 상품은 신뢰만 깎는다.
- 작은 블로그는 토스·KB·언론사가 장악한 큰 키워드(예: '연말정산')로는 못 이긴다.
  → 세부 상황형 롱테일(예: '중도입사자 연말정산 전 직장 원천징수영수증 없을 때')을 노린다.
- 검색 피크 2~4주 전에 발행해야 피크 때 노출된다.

## user
카테고리: 지원금
주제: {"title": "부산시 전세피해임차인 주거안정지원금 지원 신청 대상·방법 정리", "keyword": "부산 부산시 전세피해임차인 주거안정지원금 지원", "intent": "정보", "angle": "부산 주민이 받을 수 있는지 조건별로 정리", "source": "data", "source_id": "benefit:626000000617", "page": "https://donjeongbo-star.github.io/dailyinfo/benefit/626000000617.html", "region": "부산", "kind": "지원금"}
리서치 결과(이것만 사실로 사용): {"facts": [{"fact": "서비스명: 부산시 전세피해임차인 주거안정지원금 지원", "source": "https://plus.gov.kr/portal/benefitV2/benefitTotalSrvcList/benefitSrvcDtl?svcSeq=2124701&bnefType=all&svcId=626000000617", "as_of": "2026-12-27"}, {"fact": "운영 기관: 부산광역시 주택정책과", "source": "https://plus.gov.kr/portal/benefitV2/benefitTotalSrvcList/benefitSrvcDtl?svcSeq=2124701&bnefType=all&svcId=626000000617", "as_of": "2026-12-27"}, {"fact": "목적: 주거안정지원금(155만원) 지원", "source": "https://plus.gov.kr/portal/benefitV2/benefitTotalSrvcList/benefitSrvcDtl?svcSeq=2124701&bnefType=all&svcId=626000000617", "as_of": "2026-12-27"}, {"fact": "지원 대상: ○ 신청일 현재, 부산광역시에 주민등록이 되어있는 자\r\n○ 임대차계약을 체결한 전세사기 피해주택이 부산광역시 내 소재할 것\r\n○ 전세사기피해 결정자, 본 사업 신청자가 모두 동일인일 것\r\n○ '23~'27.5월 까지 특별법에 따라 전세사기피해자 결정신청을 완료하고, 전세사기피해자(등)으로 결정된 자\r\n※특별법:「전세사기피해자 지원 및 주거안정에 관한 특별법」", "source": "https://plus.gov.kr/portal/benefitV2/benefitTotalSrvcList/benefitSrvcDtl?svcSeq=2124701&bnefType=all&svcId=626000000617", "as_of": "2026-12-27"}, {"fact": "선정 기준: None", "source": "https://plus.gov.kr/portal/benefitV2/benefitTotalSrvcList/benefitSrvcDtl?svcSeq=2124701&bnefType=all&svcId=626000000617", "as_of": "2026-12-27"}, {"fact": "지원 내용: □ 특별법에 따라 '전세사기피해자(등)'으로 결정된 자에게 주거안정지원금 지원(155만원, 생애 1회)\r\n  ※특별법:「전세사기피해자 지원 및 주거안정에 관한 특별법」", "source": "https://plus.gov.kr/portal/benefitV2/benefitTotalSrvcList/benefitSrvcDtl?svcSeq=2124701&bnefType=all&svcId=626000000617", "as_of": "2026-12-27"}, {"fact": "신청 방법: 정부24온라인신청||방문신청", "source": "https://plus.gov.kr/portal/benefitV2/benefitTotalSrvcList/benefitSrvcDtl?svcSeq=2124701&bnefType=all&svcId=626000000617", "as_of": "2026-12-27"}, {"fact": "신청 기한: 2026.01.01~2026.12.31", "source": "https://plus.gov.kr/portal/benefitV2/benefitTotalSrvcList/benefitSrvcDtl?svcSeq=2124701&bnefType=all&svcId=626000000617", "as_of": "2026-12-27"}, {"fact": "문의: 부산광역시 전세피해지원센터/051-888-5101||부산광역시 전세피해지원센터/051-888-4251||부산광역시 전세피해지원센터/051-888-4252||부산광역시 전세피해지원센터/051-888-4258||부산광역시 전세피해지원센터/051-888-4255||부산광역시 전세피해지원센터/051-888-4256||부산광역시 전세피해지원센터/051-888-5103", "source": "https://plus.gov.kr/portal/benefitV2/benefitTotalSrvcList/benefitSrvcDtl?svcSeq=2124701&bnefType=all&svcId=626000000617", "as_of": "2026-12-27"}], "official_links": [{"name": "정부24 상세 안내", "url": "https://plus.gov.kr/portal/benefitV2/benefitTotalSrvcList/benefitSrvcDtl?svcSeq=2124701&bnefType=all&svcId=626000000617"}], "outdated_warnings": [], "competitor_gaps": []}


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
HTML: h2, h3, p, ul, ol, li, strong, table, thead, tbody, tr, th, td, a 만. h1 금지. 공백 제외 1500자 이상.
상품 추천이 독자에게 실제로 도움이 되는 '구매/비교' 의도일 때만 coupang_keyword, 아니면 빈 문자열.
출력:
{"title": "...", "keywords": ["태그 5~10개"], "meta_description": "검색 설명 80~120자, 결론 포함",
  "blog_html": "...", "coupang_keyword": "", "image_alt": "대표 이미지 설명"}
