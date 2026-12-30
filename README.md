# 자동 블로그 (Blogger)

매일 GitHub Actions가 이 프로그램을 돌려서 Blogger에 글을 올립니다. 돈이 들지 않습니다.

## 무엇을 쓰나
- **실적 정리**: 미국 대형주(config.json의 watchlist)가 SEC에 낸 실적 발표(8-K 항목 2.02)를 찾아 한국어로 정리합니다.
- **기초 해설**: 실적 글이 없는 날 저녁에, topics/guides.json의 주제를 위에서부터 한 편씩 씁니다.
- 올릴 날 하루 전에 미리 만들어요(config.json의 schedule). 월화 기본 상식, 수목 차트, 금 어닝 일정+다음 월요일 기본 상식.

## 품질 지키는 장치
- AI(제미나이)에게 원문·사실 목록에 있는 내용만 쓰게 합니다.
- 글 속 숫자를 프로그램이 원문과 하나하나 대조합니다. 원문에 없는 숫자가 있으면 '검토필요' 임시저장으로만 올리고, 공개 모드에서는 올리지 않습니다.
- 매수·매도 권유 같은 표현이 있으면 걸러 냅니다.
- 글 아래에 자료 출처, AI로 정리했다는 설명, 투자 권유가 아니라는 문구가 붙습니다.

## 공개/비공개
- config.json의 publish_mode가 "draft"면 임시저장(비공개)으로만 올라갑니다. 처음엔 이 상태로 둡니다.
- 글을 읽어 보고 괜찮으면 "publish"로 바꾸면 그다음부터 공개로 올라갑니다.

## 필요한 비밀값 (GitHub 저장소 Settings → Secrets and variables → Actions)
| 이름 | 무엇 |
|---|---|
| GEMINI_API_KEY | Google AI Studio에서 만든 제미나이 API 키 |
| BLOGGER_CLIENT_ID | Google Cloud OAuth 클라이언트 ID |
| BLOGGER_CLIENT_SECRET | Google Cloud OAuth 클라이언트 보안 비밀 |
| BLOGGER_REFRESH_TOKEN | OAuth Playground에서 받은 갱신 토큰 |
| BLOGGER_BLOG_ID | 블로그 ID(숫자) |
| SEC_CONTACT_EMAIL | SEC가 요구하는 연락 메일(프로그램 접속 때 SEC에만 보냄) |

## 실행 시간 (한국시간)
- 오전 8시 10분, 밤 10시 10분 (.github/workflows/blog.yml)
- Actions 탭 → 자동 블로그 → Run workflow 에서 check(연결 확인)나 run(바로 올리기)을 직접 돌릴 수 있습니다.

## 파일
- blogbot/ 프로그램, topics/guides.json 해설 주제, state/history.json 올린 기록(자동 저장), tests/ 시험
- 시험: `python -m unittest tests/test_checks.py`, `python -m blogbot.main preview --fixture`
