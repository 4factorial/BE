import json
from collections.abc import Callable
from datetime import date
from typing import Any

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
        "embedding_api_key": "test-key",
        "embedding_base_url": "https://ai.example.com/v1/",
        "embedding_model": "test-model",
    }
    return Settings(_env_file=None, **defaults | values)


def vector(value: float, dimensions: int = 1024) -> list[float]:
    return [value] * dimensions


async def embed(
    texts: list[str], handler: Callable[[httpx.Request], httpx.Response], **settings: str
) -> list[list[float]]:
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        return await RagClient(http_client, make_settings(**settings)).embed(texts)


def respond(*items: tuple[int, list[float]]) -> Callable[[httpx.Request], httpx.Response]:
    data: list[dict[str, Any]] = [{"index": i, "embedding": e} for i, e in items]
    return lambda request: httpx.Response(200, json={"data": data})


def fail_if_called(request: httpx.Request) -> httpx.Response:
    raise AssertionError("API를 호출하면 안 된다")


async def test_embed_sends_request_and_keeps_input_order():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return respond((1, vector(0.2)), (0, vector(0.1)))(request)

    assert await embed(["첫째", "둘째"], handler) == [vector(0.1), vector(0.2)]
    assert str(requests[0].url) == "https://ai.example.com/v1/embeddings"
    assert requests[0].headers["authorization"] == "Bearer test-key"
    assert json.loads(requests[0].content) == {"model": "test-model", "input": ["첫째", "둘째"]}


async def test_embed_without_texts_does_not_call_api():
    assert await embed([], fail_if_called) == []


async def test_embed_requires_settings():
    with pytest.raises(RuntimeError, match="EMBEDDING_API_KEY"):
        async with httpx.AsyncClient(transport=httpx.MockTransport(fail_if_called)) as http_client:
            settings = make_settings().model_copy(update={"embedding_api_key": None})
            await RagClient(http_client, settings).embed(["글"])


@pytest.mark.parametrize(
    "handler",
    [
        respond((0, vector(0.1))),
        respond((0, vector(0.1)), (0, vector(0.2))),
        respond((0, vector(0.1)), (1, vector(0.2, dimensions=768))),
    ],
    ids=["missing", "duplicated", "wrong-dimensions"],
)
async def test_embed_rejects_unexpected_response(handler):
    with pytest.raises(ValueError, match="임베딩"):
        await embed(["첫째", "둘째"], handler)


async def test_embed_raises_on_api_error():
    with pytest.raises(httpx.HTTPStatusError):
        await embed(["글"], lambda request: httpx.Response(500))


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
        {"answer": None, "notice_ids": []},
        {"answer": "답변", "notice_ids": ["17"]},
        {"answer": "답변", "notice_ids": [True]},
    ],
)
async def test_answer_rejects_unexpected_response(body):
    with pytest.raises(ValueError, match="답변 응답"):
        await answer(lambda request: httpx.Response(200, json=body))


@pytest.mark.parametrize("status", [401, 422, 503])
async def test_answer_raises_on_api_error(status):
    with pytest.raises(httpx.HTTPStatusError):
        await answer(lambda request: httpx.Response(status))
