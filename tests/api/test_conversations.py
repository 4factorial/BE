import asyncio
import json
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_conversation_repository, get_session
from app.core.clock import KST
from app.main import app
from app.models import Board, ChatTurn, Conversation
from app.services.chat_service import AI_UNAVAILABLE_ANSWER
from app.services.rag_client import RagResult

NOW = datetime(2026, 12, 18, 15, 0, tzinfo=KST)
PATH = "/api/v1/conversations"


class FakeSession:
    def __init__(self):
        self.commits = 0

    async def commit(self):
        self.commits += 1


def _position(conversation):
    return conversation.updated_at, conversation.id


class FakeConversationRepository:
    def __init__(self):
        self.conversations = []
        self.turns = []
        self.created = 0

    def _owned(self, owner, keyword=None, bookmarked_only=False):
        return [
            c
            for c in sorted(self.conversations, key=_position, reverse=True)
            if c.visitor_id in owner.visitor_ids
            and (keyword is None or keyword in c.title)
            and (c.is_bookmarked or not bookmarked_only)
        ]

    async def create(self, owner, title):
        # 커서가 시각을 초 단위로 자르면 테스트가 실패하도록 마이크로초만 다르게 한다.
        updated_at = NOW + timedelta(microseconds=self.created)
        self.created += 1
        conversation = Conversation(
            id=uuid4(),
            visitor_id=owner.visitor_ids[0],
            title=title,
            is_bookmarked=False,
            created_at=NOW,
            updated_at=updated_at,
        )
        self.conversations.append(conversation)
        return conversation

    async def update(self, owner, conversation_id, title=None, is_bookmarked=None):
        for conversation in self._owned(owner):
            if conversation.id == conversation_id:
                if title is not None:
                    conversation.title = title
                if is_bookmarked is not None:
                    conversation.is_bookmarked = is_bookmarked
                return conversation
        return None

    async def delete(self, owner, conversation_id):
        if not await self.exists(owner, conversation_id):
            return False
        self.conversations = [c for c in self.conversations if c.id != conversation_id]
        return True

    async def exists(self, owner, conversation_id):
        return any(c.id == conversation_id for c in self._owned(owner))

    async def count(self, owner, keyword=None, bookmarked_only=False):
        return len(self._owned(owner, keyword, bookmarked_only))

    async def list_recent(self, owner, offset, limit, keyword=None, bookmarked_only=False):
        return self._owned(owner, keyword, bookmarked_only)[offset : offset + limit]

    async def list_after(self, owner, cursor, limit):
        return [
            c
            for c in self._owned(owner)
            if cursor is None or _position(c) < (cursor.updated_at, cursor.id)
        ][:limit]

    async def add_turn(self, conversation_id, question, answer, sources, gen_time):
        if all(c.id != conversation_id for c in self.conversations):
            return None
        turn = ChatTurn(
            id=len(self.turns) + 1,
            conversation_id=conversation_id,
            question=question,
            answer=answer,
            sources=sources,
            gen_time=gen_time,
            created_at=NOW + timedelta(minutes=len(self.turns)),
        )
        self.turns.append(turn)
        return turn

    async def count_turns(self, conversation_id):
        return len([t for t in self.turns if t.conversation_id == conversation_id])

    async def list_turns(self, conversation_id, offset, limit):
        turns = [t for t in self.turns if t.conversation_id == conversation_id]
        return turns[offset : offset + limit]


@pytest.fixture
def session():
    return FakeSession()


@pytest.fixture
def repository(client, session):
    repository = FakeConversationRepository()
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[get_conversation_repository] = lambda: repository
    return repository


@pytest.fixture
def visitor():
    return {"Cookie": f"visitor_id={uuid4()}"}


@pytest.fixture
def start(client, repository, visitor):
    def _start(question="신청 가능한 공모전 알려줘"):
        return client.post(PATH, json={"question": question}, headers=visitor)

    return _start


def test_first_question_creates_conversation(start, session):
    response = start("  교내 공모전\n알려줘 ")

    assert response.status_code == 201
    assert response.json()["code"] == "SUCCESS"
    data = response.json()["data"]
    assert set(data) == {"id", "title", "isBookmarked", "createdAt", "updatedAt", "turn"}
    assert data["isBookmarked"] is False
    assert data["title"] == "교내 공모전 알려줘"
    assert data["createdAt"] == "2026-12-18T15:00:00+09:00"
    turn = data["turn"]
    assert set(turn) == {"id", "question", "answer", "sources", "genTime", "createdAt"}
    assert turn["answer"] == "신청할 수 있습니다."
    assert turn["sources"] == ["https://example.com/notices/1"]
    assert session.commits == 1


def test_next_question_is_added_and_listed_in_order(client, start, visitor, rag_client):
    conversation_id = start("첫 질문").json()["data"]["id"]

    response = client.post(
        f"{PATH}/{conversation_id}/turns", json={"question": "둘째 질문"}, headers=visitor
    )
    turns = client.get(f"{PATH}/{conversation_id}/turns", headers=visitor)

    assert response.status_code == 201
    assert response.json()["data"]["question"] == "둘째 질문"
    assert [t["question"] for t in turns.json()["data"]["content"]] == ["첫 질문", "둘째 질문"]
    assert turns.json()["data"]["totalElements"] == 2
    assert [question for question, *_ in rag_client.calls] == ["첫 질문", "둘째 질문"]


@pytest.mark.parametrize(
    ("scope", "board"),
    [
        ({}, None),
        ({"board": None}, None),
        ({"board": "general"}, Board.GENERAL),
        ({"board": "academic"}, Board.ACADEMIC),
    ],
)
def test_selected_board_is_passed_to_ai(client, repository, visitor, rag_client, scope, board):
    payload = {"question": "질문"} | scope

    started = client.post(PATH, json=payload, headers=visitor)
    path = f"{PATH}/{started.json()['data']['id']}/turns"
    asked = client.post(path, json=payload, headers=visitor)

    assert [started.status_code, asked.status_code] == [201, 201]
    assert [call[2] for call in rag_client.calls] == [board, board]


def test_ai_failure_is_saved_as_unavailable_answer(start, rag_client):
    rag_client.error = RuntimeError()

    response = start("공모전은 언제까지야?")

    assert response.status_code == 201
    turn = response.json()["data"]["turn"]
    assert (turn["answer"], turn["sources"]) == (AI_UNAVAILABLE_ANSWER, [])


def test_nul_in_ai_answer_is_removed_before_saving(client, start, visitor, repository, rag_client):
    rag_client.result = RagResult(answer="오늘\x00까지\n입니다.\x00", notice_ids=[1])

    conversation_id = start().json()["data"]["id"]
    response = client.post(
        f"{PATH}/{conversation_id}/turns", json={"question": "둘째 질문"}, headers=visitor
    )

    assert response.json()["data"]["answer"] == "오늘까지\n입니다."
    assert response.json()["data"]["sources"] == ["https://example.com/notices/1"]
    assert [turn.answer for turn in repository.turns] == ["오늘까지\n입니다."] * 2


def test_list_and_search(client, start, visitor):
    start("공모전 일정")
    start("장학금 신청")

    listed = client.get(PATH, headers=visitor).json()["data"]
    found = client.get(f"{PATH}/search", params={"q": " 장학금 "}, headers=visitor).json()["data"]
    past_end = client.get(f"{PATH}/search", params={"q": "장학금", "page": 10**30}, headers=visitor)

    assert [c["title"] for c in listed["content"]] == ["장학금 신청", "공모전 일정"]
    assert [c["title"] for c in found["content"]] == ["장학금 신청"]
    assert found["totalElements"] == 1
    assert past_end.json()["data"]["content"] == []


def test_list_continues_from_cursor(client, start, visitor):
    for number in range(5):
        start(f"질문 {number}")

    def load(**params):
        data = client.get(PATH, params={"size": 2} | params, headers=visitor).json()["data"]
        assert set(data) == {"content", "nextCursor"}
        return [c["title"] for c in data["content"]], data["nextCursor"]

    first, cursor = load()
    second, next_cursor = load(cursor=cursor)
    third, last_cursor = load(cursor=next_cursor)

    assert [first, second, third] == [["질문 4", "질문 3"], ["질문 2", "질문 1"], ["질문 0"]]
    assert last_cursor is None
    assert load(size=5)[1] is None


def test_list_continues_after_cursor_conversation_is_deleted(client, start, visitor):
    ids = [start(f"질문 {number}").json()["data"]["id"] for number in range(4)]
    first = client.get(PATH, params={"size": 2}, headers=visitor).json()["data"]
    assert [c["id"] for c in first["content"]] == [ids[3], ids[2]]

    client.delete(f"{PATH}/{ids[2]}", headers=visitor)
    response = client.get(PATH, params={"size": 2, "cursor": first["nextCursor"]}, headers=visitor)

    assert response.status_code == 200
    assert [c["id"] for c in response.json()["data"]["content"]] == [ids[1], ids[0]]
    assert response.json()["data"]["nextCursor"] is None


def test_other_visitor_cannot_see_or_ask(client, start, rag_client):
    conversation_id = start().json()["data"]["id"]
    other = {"Cookie": f"visitor_id={uuid4()}"}
    path = f"{PATH}/{conversation_id}/turns"
    rag_client.calls.clear()

    responses = [
        client.get(path, headers=other),
        client.post(path, json={"question": "질문"}, headers=other),
    ]

    assert [r.status_code for r in responses] == [404, 404]
    assert {r.json()["code"] for r in responses} == {"COMMON_NOT_FOUND"}
    assert client.get(PATH, headers=other).json()["data"]["content"] == []
    assert rag_client.calls == []


def test_bookmark_can_be_set_and_cancelled(client, start, visitor, session):
    marked, other = (start(title).json()["data"]["id"] for title in ("북마크할 방", "다른 방"))
    commits = session.commits

    def bookmark(is_bookmarked):
        return client.patch(
            f"{PATH}/{marked}", json={"isBookmarked": is_bookmarked}, headers=visitor
        )

    def bookmarks():
        return client.get(f"{PATH}/bookmarks", headers=visitor).json()["data"]

    assert bookmarks()["content"] == []

    for _ in range(2):
        response = bookmark(True)
        assert response.status_code == 200
        assert response.json()["data"] == {
            "id": marked,
            "title": "북마크할 방",
            "isBookmarked": True,
            "createdAt": "2026-12-18T15:00:00+09:00",
            "updatedAt": "2026-12-18T15:00:00+09:00",
        }
    assert session.commits == commits + 2
    assert [c["id"] for c in bookmarks()["content"]] == [marked]
    assert bookmarks()["totalElements"] == 1
    listed = client.get(PATH, headers=visitor).json()["data"]["content"]
    assert {c["id"]: c["isBookmarked"] for c in listed} == {marked: True, other: False}

    assert bookmark(False).json()["data"]["isBookmarked"] is False
    assert bookmarks()["content"] == []


def test_other_visitor_cannot_bookmark_or_see_bookmarks(client, start, visitor):
    path = f"{PATH}/{start().json()['data']['id']}"
    other = {"Cookie": f"visitor_id={uuid4()}"}
    client.patch(path, json={"isBookmarked": True}, headers=visitor)

    response = client.patch(path, json={"isBookmarked": False}, headers=other)

    assert response.status_code == 404
    assert response.json()["code"] == "COMMON_NOT_FOUND"
    assert client.get(f"{PATH}/bookmarks", headers=other).json()["data"]["content"] == []
    own = client.get(f"{PATH}/bookmarks", headers=visitor).json()["data"]
    assert own["totalElements"] == 1


def test_title_can_be_changed(client, start, visitor, session):
    renamed, other = (start(title).json()["data"]["id"] for title in ("이전 제목", "다른 방"))
    before = client.get(PATH, headers=visitor).json()["data"]["content"]
    client.patch(f"{PATH}/{renamed}", json={"isBookmarked": True}, headers=visitor)
    commits = session.commits

    response = client.patch(
        f"{PATH}/{renamed}", json={"title": "  장학금\n 정리 "}, headers=visitor
    )

    assert response.status_code == 200
    changed = next(c for c in before if c["id"] == renamed)
    assert response.json()["data"] == changed | {"title": "장학금 정리", "isBookmarked": True}
    assert session.commits == commits + 1
    listed = client.get(PATH, headers=visitor).json()["data"]["content"]
    assert [(c["id"], c["title"]) for c in listed] == [
        (other, "다른 방"),
        (renamed, "장학금 정리"),
    ]


def test_title_and_bookmark_can_be_changed_together(client, start, visitor):
    path = f"{PATH}/{start().json()['data']['id']}"

    both = client.patch(path, json={"title": "가" * 50, "isBookmarked": True}, headers=visitor)
    bookmark_only = client.patch(path, json={"isBookmarked": False}, headers=visitor)

    data = both.json()["data"]
    assert (data["title"], data["isBookmarked"]) == ("가" * 50, True)
    data = bookmark_only.json()["data"]
    assert (data["title"], data["isBookmarked"]) == ("가" * 50, False)


def test_other_visitor_cannot_change_title(client, start, visitor):
    conversation_id = start("원래 제목").json()["data"]["id"]

    response = client.patch(
        f"{PATH}/{conversation_id}",
        json={"title": "바꾼 제목"},
        headers={"Cookie": f"visitor_id={uuid4()}"},
    )

    assert response.status_code == 404
    assert response.json()["code"] == "COMMON_NOT_FOUND"
    listed = client.get(PATH, headers=visitor).json()["data"]["content"]
    assert [c["title"] for c in listed] == ["원래 제목"]


def test_delete_conversation(client, start, visitor, session):
    kept, deleted = (start(title).json()["data"]["id"] for title in ("남길 방", "지울 방"))
    commits = session.commits

    response = client.delete(f"{PATH}/{deleted}", headers=visitor)

    assert response.status_code == 204
    assert response.content == b""
    assert session.commits == commits + 1
    listed = client.get(PATH, headers=visitor).json()["data"]["content"]
    assert [c["id"] for c in listed] == [kept]
    assert client.get(f"{PATH}/{deleted}/turns", headers=visitor).status_code == 404
    assert client.delete(f"{PATH}/{deleted}", headers=visitor).status_code == 404


def test_other_visitor_cannot_delete(client, start, visitor):
    conversation_id = start().json()["data"]["id"]

    response = client.delete(
        f"{PATH}/{conversation_id}", headers={"Cookie": f"visitor_id={uuid4()}"}
    )

    assert response.status_code == 404
    assert response.json()["code"] == "COMMON_NOT_FOUND"
    assert len(client.get(PATH, headers=visitor).json()["data"]["content"]) == 1


def test_conversation_deleted_while_answering_returns_404(
    client, start, visitor, repository, rag_client, monkeypatch
):
    conversation_id = start().json()["data"]["id"]
    answer = rag_client.answer

    async def delete_then_answer(question, today, board):
        repository.conversations.clear()
        return await answer(question, today, board)

    monkeypatch.setattr(rag_client, "answer", delete_then_answer)

    response = client.post(
        f"{PATH}/{conversation_id}/turns", json={"question": "질문"}, headers=visitor
    )

    assert response.status_code == 404
    assert response.json()["code"] == "COMMON_NOT_FOUND"


async def post_and_disconnect(path, visitor, generating):
    """AI가 답변을 만들기 시작하면 연결을 끊는 브라우저를 흉내 내고 응답 상태를 돌려준다."""
    body = json.dumps({"question": "질문"}).encode()
    messages = [{"type": "http.request", "body": body, "more_body": False}]
    sent = []

    async def receive():
        if messages:
            return messages.pop()
        await generating.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "https",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [(b"cookie", visitor["Cookie"].encode())],
        "client": ("test", 1),
        "server": ("testserver", 443),
    }
    await app(scope, receive, send)
    return sent[0]["status"]


@pytest.mark.anyio
@pytest.mark.parametrize("in_conversation", [False, True])
async def test_disconnect_stops_answer_and_saves_nothing(
    client, start, visitor, repository, session, rag_client, monkeypatch, in_conversation
):
    path = PATH
    if in_conversation:
        path = f"{PATH}/{start('첫 질문').json()['data']['id']}/turns"
    saved = len(repository.conversations), len(repository.turns)
    generating, cancelled = asyncio.Event(), asyncio.Event()

    async def answer_until_cancelled(question, today, board):
        generating.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.set()
            raise

    monkeypatch.setattr(rag_client, "answer", answer_until_cancelled)

    assert await post_and_disconnect(path, visitor, generating) == 499
    assert cancelled.is_set()
    assert (len(repository.conversations), len(repository.turns)) == saved


@pytest.fixture
def browser(client, repository):
    # 방문자 쿠키가 Secure라서 https 주소여야 다음 요청에 실린다.
    return TestClient(app, base_url="https://testserver", raise_server_exceptions=False)


def issued_visitor_id(response):
    [(name, value)] = response.cookies.items()
    assert name.startswith("visitor_id_")
    return value


def test_first_list_issues_session_cookie_used_by_next_requests(browser):
    response = browser.get(PATH)

    cookie = response.headers["set-cookie"]
    visitor_id = issued_visitor_id(response)
    assert UUID(visitor_id).version == 4
    assert visitor_id not in response.text
    assert all(part in cookie for part in ("HttpOnly", "Secure", "SameSite=lax", "Path=/api"))
    assert "max-age" not in cookie.lower() and "expires" not in cookie.lower()

    started = browser.post(PATH, json={"question": "첫 질문"})
    path = f"{PATH}/{started.json()['data']['id']}"
    listed = browser.get(PATH)
    assert len(listed.json()["data"]["content"]) == 1
    assert browser.get(f"{path}/turns").status_code == 200
    assert browser.delete(path).status_code == 204
    for later in (started, listed):
        assert "set-cookie" not in later.headers
    for each in (response, started, listed):
        assert each.headers["cache-control"] == "no-store"


@pytest.mark.anyio
@pytest.mark.parametrize("list_first", [True, False])
async def test_two_tabs_asking_first_question_at_once_share_conversations(
    client, repository, rag_client, list_first
):
    rag_client.delay_seconds = 0.05
    # 쿠키 저장소가 하나인 클라이언트로 같은 브라우저의 두 탭을 흉내 낸다.
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="https://testserver"
    ) as browser:
        if list_first:
            await asyncio.gather(browser.get(PATH), browser.get(PATH))
        responses = await asyncio.gather(
            browser.post(PATH, json={"question": "첫째 탭"}),
            browser.post(PATH, json={"question": "둘째 탭"}),
        )
        listed = await browser.get(PATH)
        turns = [
            await browser.get(f"{PATH}/{response.json()['data']['id']}/turns")
            for response in responses
        ]

    assert [response.status_code for response in responses] == [201, 201]
    assert len(listed.json()["data"]["content"]) == 2
    assert [response.status_code for response in turns] == [200, 200]


@pytest.mark.anyio
async def test_conversation_survives_late_first_response_of_other_tab(
    client, repository, monkeypatch
):
    arrived, released = asyncio.Event(), asyncio.Event()

    async def list_after_release(owner, cursor, limit):
        arrived.set()
        await released.wait()
        return []

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="https://testserver"
    ) as browser:
        with monkeypatch.context() as patch:
            patch.setattr(repository, "list_after", list_after_release)
            late_response = asyncio.create_task(browser.get(PATH))
            await arrived.wait()
        await browser.get(PATH)
        started = await browser.post(PATH, json={"question": "첫 질문"})
        released.set()
        assert "set-cookie" in (await late_response).headers

        listed = await browser.get(PATH)
        turns = await browser.get(f"{PATH}/{started.json()['data']['id']}/turns")

    assert len(listed.json()["data"]["content"]) == 1
    assert turns.status_code == 200


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Cookie": "visitor_id=abc"},
        {"Cookie": "visitor_id=00000000-0000-0000-0000-000000000000"},
    ],
)
def test_without_valid_cookie_nothing_is_visible(client, start, headers):
    path = f"{PATH}/{start().json()['data']['id']}"

    listed = client.get(PATH, headers=headers)
    found = client.get(f"{PATH}/search", params={"q": "공모전"}, headers=headers)

    for response in (listed, found):
        assert response.status_code == 200
        assert response.json()["data"]["content"] == []
        assert issued_visitor_id(response)
    assert client.get(f"{path}/turns", headers=headers).status_code == 404
    assert client.delete(path, headers=headers).status_code == 404


def test_first_question_without_valid_cookie_also_issues_cookie(client, repository):
    response = client.post(PATH, json={"question": "질문"}, headers={"Cookie": "visitor_id=abc"})

    assert response.status_code == 201
    assert issued_visitor_id(response) == str(repository.conversations[0].visitor_id)


def test_failed_first_question_does_not_issue_cookie(client, repository):
    response = client.post(PATH, json={"question": " "})

    assert response.status_code == 422
    assert "set-cookie" not in response.headers


@pytest.mark.parametrize(
    ("method", "path", "json", "pointer"),
    [
        ("POST", "", {"question": " "}, "/question"),
        ("POST", "", {}, "/question"),
        ("POST", "", {"question": "질문", "board": "all"}, "/board"),
        ("POST", f"/{uuid4()}/turns", {"question": "질문", "board": ""}, "/board"),
        ("GET", "/search", None, "/q"),
        ("GET", "/search?q=%20", None, "/q"),
        ("GET", f"/search?q={'a' * 101}", None, "/q"),
        ("GET", "?size=101", None, "/size"),
        ("GET", "?cursor=", None, "/cursor"),
        ("GET", "?cursor=abc", None, "/cursor"),
        ("GET", "?cursor=%ED%95%9C%EA%B8%80", None, "/cursor"),
        ("GET", "/abc/turns", None, "/conversationId"),
        ("GET", "/bookmarks?size=101", None, "/size"),
        ("PATCH", "/abc", {"isBookmarked": True}, "/conversationId"),
        ("PATCH", f"/{uuid4()}", {}, ""),
        ("PATCH", f"/{uuid4()}", {"titel": "제목"}, ""),
        ("PATCH", f"/{uuid4()}", {"title": None}, "/title"),
        ("PATCH", f"/{uuid4()}", {"title": 1}, "/title"),
        ("PATCH", f"/{uuid4()}", {"title": " \n "}, "/title"),
        ("PATCH", f"/{uuid4()}", {"title": "가" * 51}, "/title"),
        ("PATCH", f"/{uuid4()}", {"title": "제목\x00"}, "/title"),
        ("PATCH", f"/{uuid4()}", {"title": None, "isBookmarked": True}, "/title"),
        ("PATCH", f"/{uuid4()}", {"isBookmarked": None}, "/isBookmarked"),
        ("PATCH", f"/{uuid4()}", {"isBookmarked": "true"}, "/isBookmarked"),
    ],
)
def test_invalid_input_returns_422(client, repository, visitor, method, path, json, pointer):
    response = client.request(method, PATH + path, json=json, headers=visitor)

    assert response.status_code == 422
    assert [e["pointer"] for e in response.json()["data"]] == [pointer]


@pytest.mark.parametrize(
    ("title", "code", "detail"),
    [
        (" ", "too_short", "1자 이상이어야 합니다."),
        ("가" * 51, "too_long", "50자 이하여야 합니다."),
        (1, "invalid_type", "문자열이어야 합니다."),
    ],
)
def test_invalid_title_explains_reason(client, repository, visitor, title, code, detail):
    response = client.patch(f"{PATH}/{uuid4()}", json={"title": title}, headers=visitor)

    assert response.json()["data"] == [{"pointer": "/title", "code": code, "detail": detail}]


def test_database_down_returns_503(client_without_database, visitor):
    response = client_without_database.get(PATH, headers=visitor)

    assert response.status_code == 503
    assert response.json()["code"] == "COMMON_SERVICE_UNAVAILABLE"


@pytest.mark.parametrize("method", ["POST", "PATCH", "DELETE"])
def test_browser_may_call_from_allowed_origin(client, method):
    response = client.options(
        PATH,
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": method,
            "Access-Control-Request-Headers": "content-type",
        },
    )

    assert response.status_code == 200
