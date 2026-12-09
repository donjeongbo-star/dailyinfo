"""네이버 블로그: 공식 글쓰기 API가 없어 자동 '발행'은 하지 않습니다.

매크로(브라우저 자동조작)는 약관 위반 → 저품질·정지 위험이 커서 의도적으로 넣지 않았습니다.
대신 발행 시간에 승인 이슈에 '복사용 초안 링크'를 댓글로 달아 휴대폰 알림이 오게 합니다.
"""
from __future__ import annotations


def publish(account, conf: dict, post: dict, ctx: dict) -> dict:
    draft_url = ctx.get("naver_draft_url", "")
    blog_id = conf.get("blog_id", "")
    write_url = f"https://blog.naver.com/{blog_id}/postwrite" if blog_id else "https://blog.naver.com"
    return {
        "id": "manual",
        "url": write_url,
        "manual": True,
        "note": (f"📝 네이버 발행 시간입니다.\n1) 초안 열기: {draft_url}\n"
                 f"2) 전체 복사 → {write_url} 에 붙여넣기 → 발행\n"
                 "※ 블로그용 글과 문장을 다르게 다시 쓴 버전이라 유사문서 걱정이 적습니다."),
    }
