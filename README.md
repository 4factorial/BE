# KAU 공지 챗봇 서버

한국항공대학교 일반공지·학사공지를 바탕으로 질문에 답변과 출처 링크를 돌려주는 FastAPI 서버.

이 서버는 프론트와 AI 서버를 잇는다. 공지 수집은 [crawler](https://github.com/4factorial/crawler), 공지 분석과 검색·답변 생성은 [AI](https://github.com/4factorial/AI) 레포지토리가 맡는다. 세 레포지토리는 같은 PostgreSQL을 쓴다.

## 기술 스택

- Python 3.12, FastAPI, Pydantic v2
- PostgreSQL + pgvector, SQLAlchemy 2 비동기(asyncpg), Alembic
- uv, Ruff, pytest
- Railway (싱가포르 리전, Docker)

## API

| 메서드와 경로 | 용도 |
| --- | --- |
| `POST /api/chat` | 질문 답변 (심사용). 대화를 저장하지 않는다 |
| `POST /api/v1/conversations` | 첫 질문으로 대화방 생성, 답변 반환. `board`로 검색 범위 선택 |
| `GET /api/v1/conversations?cursor=&size=` | 내 대화방 목록 (최근 대화순, 커서 방식) |
| `GET /api/v1/conversations/search?q=` | 내 대화방 검색 (제목·질문·답변) |
| `GET /api/v1/conversations/bookmarks` | 북마크한 내 대화방 목록 (최근 대화순) |
| `PATCH /api/v1/conversations/{conversationId}` | 대화방 제목 수정(`title`), 북마크 설정·취소(`isBookmarked`) |
| `DELETE /api/v1/conversations/{conversationId}` | 대화방과 그 안의 대화 삭제 |
| `POST /api/v1/conversations/{conversationId}/turns` | 대화방에서 이어서 질문. `board`로 검색 범위 선택 |
| `GET /api/v1/conversations/{conversationId}/turns` | 대화방의 질문·답변 목록 (오래된 순) |
| `POST /api/v1/auth/login` | 이메일·비밀번호 로그인 |
| `POST /api/v1/auth/logout` | 로그아웃 |
| `GET /api/v1/auth/me` | 로그인 상태 확인. 로그인하지 않았으면 `401` |
| `DELETE /api/v1/admin/expired-conversations` | 3일 지난 익명 대화방 전부 삭제 (관리자 전용) |
| `GET /api/v1/notices` | 공지 목록 |
| `GET /api/v1/notices/{noticeId}` | 공지 상세 |
| `GET /health` | 서버·DB 상태 확인 |

```json
{ "question": "일반공지에서 현재 신청 가능한 교내 공모전 알려줘" }
```

```json
{
  "answer": "한국어 답변. 링크는 넣지 않는다",
  "sources": ["답변 근거로 쓴 공지의 원문 URL"],
  "gen_time": 1250
}
```

- 관련 공지가 없으면 `200`으로 찾지 못했다고 답하고 `sources`는 `[]`다.
- AI 호출이 실패하거나 늦으면 `200`으로 답변할 수 없다는 고정 안내 문구를 보내고 `sources`는 `[]`다. 출처를 조회할 DB를 쓸 수 없으면 `503`이다.
- 대화방 질문의 `board`는 `general`(일반공지)이나 `academic`(학사공지)이다. 생략하거나 `null`이면 전체 공지에서 찾는다. `/api/chat`은 항상 전체에서 찾는다.
- 대화방 질문의 답변을 기다리는 중에 클라이언트가 연결을 끊으면(정지 버튼, 새로고침) AI 호출을 취소하고 질문과 답변을 저장하지 않는다. `/api/chat`에는 적용하지 않는다.
- 로그인 없이 쓰는 대화의 주인은 `visitor_id_<임의 값>` 쿠키로 구분한다. 서버가 대화방 API의 첫 호출에 발급하고 브라우저를 닫으면 사라진다. 여러 탭이 동시에 접속해 쿠키가 둘 이상 생기면 모두 같은 방문자로 본다. 프론트는 페이지를 열 때 `GET /api/v1/conversations`를 먼저 부르고, `/api`를 프론트 주소 아래로 프록시하고 `/api/...` 상대 경로로 호출한다.
- 대화방 목록은 커서 방식이다. 첫 요청은 `cursor` 없이 보내고, 응답의 `nextCursor`를 다음 요청의 `cursor`로 그대로 넘긴다. `nextCursor`가 `null`이면 마지막이다. `size`는 기본 20, 1~100이다. 대화방 검색, 북마크 목록, 대화 목록, 공지 목록은 `page`·`size` 방식이다.
- 나머지 API와 모든 오류 응답은 `code`, `message`, `data` 형식이다. `/health`의 정상 응답은 예외다.

## 구조

```
app/
├── main.py           # 앱 생성, 라우터·예외 처리기 등록, 새 공지 주기적 등록
├── core/             # 설정, DB 연결, 로깅, 공통 예외
├── api/              # 엔드포인트
├── schemas/          # 요청·응답 형식
├── services/         # 업무 흐름, AI 서버 호출(rag_client.py)
├── repositories/     # DB 쿼리
├── models/           # DB 테이블
└── cleaner/          # 오래된 익명 대화방 삭제 예약 실행
migrations/           # Alembic
tests/                # app/과 같은 구조
```

호출 방향은 `api → services → repositories → models` 한쪽으로만 간다.

## 데이터

| 테이블 | 만들고 쓰는 곳 | 이 서버에서 |
| --- | --- | --- |
| `crawl.*` | 크롤러 | `crawl.notices`를 읽기만 한다. Alembic 대상이 아니다 |
| `public.notice_analyses` | 이 서버 (Alembic) | 새 공지에 정수 ID를 붙여 등록한다. 분석 결과(신청 기간, 대상, 신청 방법)는 읽기만 한다 |
| `public.conversations`, `public.chat_turns` | 이 서버 (Alembic) | 대화방과 질문·답변 저장. 주인은 익명 방문자나 사용자 중 하나다 |
| `public.users`, `public.login_sessions` | 이 서버 (Alembic) | 계정(역할 `USER`, `ADMIN`)과 로그인 세션 |

- `crawl.notices`와 `notice_analyses`는 `source_id` + `notice_id`로 연결한다. API의 `noticeId`와 `RagResult.notice_ids`는 `notice_analyses.id`다.
- `content_hash`가 `crawl.notices`와 다르면 원문이 바뀐 것이므로 예전 분석 결과를 쓰지 않는다.
- 서버가 켜져 있는 동안 10분마다 새 공지를 등록한다. 등록되지 않은 공지는 공지 API와 AI 검색에 나오지 않는다.
- 크롤러가 `privacy_review`, `unavailable`로 표시한 공지는 API와 답변에 나오지 않는다.

## 개발 원칙

1. `POST /api/chat`은 항상 정해진 형식으로 응답한다.
2. 답변의 날짜·숫자·신청 방법·출처는 원문과 일치해야 한다. 원문에서 확인되지 않는 값은 저장하거나 답하지 않는다.
3. 출처 URL은 LLM이 만들지 않고 서버가 DB에서 조회해 붙인다.
4. "오늘"과 "현재"는 항상 한국 시간 기준이다. 신청 가능 여부는 저장하지 않고 조회할 때 계산한다.
5. 이 서버에 답변 생성, 공지 분석, 검색, 임베딩 코드를 두지 않는다. AI 서버는 `services/rag_client.py`로만 호출한다. 입력·출력을 바꿀 때는 AI 담당자와 먼저 합의한다.
6. 예상 질문의 답을 코드·DB·프롬프트에 미리 넣지 않는다 (공모전 규정).
7. `.env`, API 키, 비밀번호는 커밋하지 않는다.

## 로컬 실행

필요한 것: [uv](https://docs.astral.sh/uv/getting-started/installation/), Docker. Python 3.12는 uv가 설치한다.

```bash
docker run -d --name kau-chatbot-db -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=kau_chatbot -p 5432:5432 pgvector/pgvector:pg16
```

`.env.example`을 `.env`로 복사하고 값을 채운다. 5432 포트를 이미 쓰고 있으면 `-p 5433:5432`로 바꾸고 `DATABASE_URL`의 포트도 맞춘다.

```bash
uv sync
uv run alembic upgrade head
```

크롤러 레포지토리에서 같은 `DATABASE_URL`로 공지를 수집한 뒤 서버를 실행한다. 새 공지는 서버가 시작할 때와 그 뒤 10분마다 등록된다. 크롤러를 한 번도 실행하지 않으면 `crawl.notices`가 없어 공지 조회가 `503`으로 응답한다.

```bash
uv run uvicorn app.main:app --reload
```

API 문서: http://localhost:8000/docs

```bash
curl 'http://localhost:8000/api/chat' --json '{"question":"일반공지에서 현재 신청 가능한 교내 공모전 알려줘"}'
```

## 관리자 계정 추가

1. 비밀번호 해시를 만든다. 실행하면 비밀번호를 묻고 해시를 출력한다.

```bash
uv run python -c "from getpass import getpass; from argon2 import PasswordHasher; print(PasswordHasher().hash(getpass()))"
```

2. DB에서 실행한다. 이메일은 소문자로 쓰고, `email_verified_at`이 비어 있으면 로그인할 수 없다.

```sql
INSERT INTO users (email, password_hash, role, email_verified_at)
VALUES ('관리자 이메일', '위에서 만든 해시', 'ADMIN', now());
```

로그인하면 받는 `session_token` 쿠키로 관리자 API를 호출한다. 쿠키가 `Secure`라서 배포 주소는 `https`여야 한다. 로컬에서는 http://localhost:8000/docs 에서 로그인한 뒤 바로 호출할 수 있다.

## 검사

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

테스트는 외부 AI API 없이 실행된다. DB 쿼리 테스트는 `TEST_DATABASE_URL`에 비어 있는 테스트용 DB(pgvector 설치)를 지정했을 때만 실행되고, 끝나면 변경을 모두 되돌린다.

## 브랜치와 커밋

| 브랜치 | 용도 |
| --- | --- |
| `main` | 배포용. `develop`에서 PR로만 합친다 |
| `develop` | 배포 전 통합. 작업 브랜치에서 PR로만 합친다 |
| `유형/작업명` | 작업 브랜치 |

- 작업 브랜치는 `develop`에서 만들고, 이름은 `유형/작업명`으로 짓는다. 작업명은 영어 소문자와 하이픈으로 쓴다.

| 유형 | 용도 | 예 |
| --- | --- | --- |
| `feat/` | 기능 추가 | `feat/notice-search` |
| `fix/` | 버그 수정 | `fix/deadline-boundary` |
| `refactor/` | 동작 변화 없는 구조 변경 | `refactor/chat-service` |
| `test/` | 테스트 | `test/notice-repository` |
| `docs/` | 문서 | `docs/readme` |
| `chore/` | 설정·의존성 | `chore/fastapi-setup` |

- PR은 merge commit으로 합친다. rebase, squash, force push는 하지 않는다.
- PR 전에 `ruff check`와 `pytest`를 통과시킨다.
- 커밋 메시지는 `타입: 한국어 요약` 한 줄로 쓴다. 타입은 `feat`, `fix`, `refactor`, `test`, `chore`다.

## 구현 상태

| 기능 | 상태 |
| --- | --- |
| `POST /api/chat` 형식, 검증, AI 실패 시 안내 문구 | 완료 |
| `GET /api/v1/notices`, `GET /api/v1/notices/{noticeId}`, `GET /health` | 완료 |
| 비로그인 대화방 생성·목록·대화 조회·검색·제목 수정·북마크·삭제 | 완료. 검색 기준은 고도화 필요 |
| `python -m app.cleaner` | 완료. 마지막 대화부터 3일 지난 익명 대화방을 지운다 |
| 로그인·로그아웃·로그인 상태 확인, 관리자용 익명 대화 삭제 API | 완료 |
| 학교 이메일 로그인 (학생용) | 회원가입, 이메일 인증, 로그인한 사용자의 대화 저장은 미구현 |
| `RagClient.answer` | AI 서버의 `/v1/answer` 호출까지 완료. AI 서버에 답변 생성이 연결되기 전에는 안내 문구가 나간다 |
| 질문의 공지 범위 선택(`board`) | 완료. AI 서버에 그대로 전달한다 |
| 답변 생성 정지 | 완료. 클라이언트가 연결을 끊으면 멈춘다 |
| 새 공지 등록 | 완료. 서버가 10분마다 새 공지에 ID를 붙인다 |
| 공지 분석 결과(신청 기간, 대상, 신청 방법) | AI 레포지토리 담당. 저장 방법을 정하기 전까지 비어 있다 |

## Railway 설정

| 항목 | 값 |
| --- | --- |
| 빌드 | `Dockerfile` |
| Pre-deploy Command | `alembic upgrade head` |
| Healthcheck Path | `/health` |
| Region | Southeast Asia (Singapore) |
| Serverless(유휴 시 잠들기) | 끔 |
| 대화 정리 예약 작업 | Start Command `python -m app.cleaner`, 하루 한 번. 예약 시각은 UTC. 예: `0 19 * * *` (한국 시간 04:00) |

환경변수는 `.env.example`을 따른다. `DATABASE_URL`과 `RAG_TIMEOUT_SECONDS`가 없으면 서버가 시작되지 않는다.
