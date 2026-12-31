import json
from collections.abc import Callable
from datetime import date

import httpx
import pytest

from app.core.config import Settings
from app.models import Board
from app.services.rag_client import RagClient, RagResult

pytestmark = pytest.mark.anyio


def make_settings(**values: str) -> Settings:
    defaults = {
        "database_url": "postgresql://host/db",
        "rag_timeout_seconds": "1",
        "ai_api_key": "ai-key",
        "ai_base_url": "https://ai.example.com/v1/",
    }
    return Settings(_env_file=None, **defaults | values)


def fail_if_called(request: httpx.Request) -> httpx.Response:
    raise AssertionError("API를 호출하면 안 된다")


async def answer(
    handler: Callable[[httpx.Request], httpx.Response], board: Board | None = None
) -> RagResult:
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        client = RagClient(http_client, make_settings())
        return await client.answer("장학금 언제까지야?", date(2026, 12, 31), board)


@pytest.mark.parametrize(
    ("board", "extra"),
    [(None, {}), (Board.GENERAL, {"board": "general"}), (Board.ACADEMIC, {"board": "academic"})],
)
async def test_answer_sends_question_and_selected_board(board, extra):
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"answer": "오늘까지입니다.", "notice_ids": [17]})

    assert await answer(handler, board) == RagResult(answer="오늘까지입니다.", notice_ids=[17])
    [request] = requests
    assert (request.method, str(request.url)) == ("POST", "https://ai.example.com/v1/answer")
    assert request.headers["authorization"] == "Bearer ai-key"
    expected = {"question": "장학금 언제까지야?", "today": "2026-12-31"} | extra
    assert json.loads(request.content) == expected


@pytest.mark.parametrize("missing", ["ai_api_key", "ai_base_url"])
async def test_answer_requires_settings(missing):
    async with httpx.AsyncClient(transport=httpx.MockTransport(fail_if_called)) as http_client:
        settings = make_settings().model_copy(update={missing: None})
        with pytest.raises(RuntimeError, match="AI_API_KEY"):
            await RagClient(http_client, settings).answer("질문", date(2026, 12, 31))


@pytest.mark.parametrize(
    "body",
    [
        [],
        {"answer": "답변"},
        {"answer": " ", "notice_ids": []},
        {"answer": "\x00", "notice_ids": []},
        {"answer": " \x00\n\x00 ", "notice_ids": []},
        {"answer": None, "notice_ids": []},
        {"answer": "답변", "notice_ids": ["17"]},
        {"answer": "답변", "notice_ids": [True]},
        {"answer": "답변", "notice_ids": [1, 2**63]},
        {"answer": "답변", "notice_ids": [-(2**63) - 1]},
    ],
)
async def test_answer_rejects_unexpected_response(body):
    with pytest.raises(ValueError, match="답변 응답"):
        await answer(lambda request: httpx.Response(200, json=body))


async def test_nul_is_removed_from_answer():
    body = {"answer": "오늘\x00까지\n입니다.\x00", "notice_ids": [17]}

    result = await answer(lambda request: httpx.Response(200, json=body))

    assert result == RagResult(answer="오늘까지\n입니다.", notice_ids=[17])


async def test_answer_accepts_largest_database_id():
    body = {"answer": "답변", "notice_ids": [2**63 - 1]}

    result = await answer(lambda request: httpx.Response(200, json=body))

    assert result.notice_ids == [2**63 - 1]


@pytest.mark.parametrize("status", [401, 422, 503])
async def test_answer_raises_on_api_error(status):
    with pytest.raises(httpx.HTTPStatusError):
        await answer(lambda request: httpx.Response(status))
