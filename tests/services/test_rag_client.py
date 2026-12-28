import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from app.core.config import Settings
from app.services.rag_client import RagClient

pytestmark = pytest.mark.anyio


def make_settings(**values: str) -> Settings:
    defaults = {
        "database_url": "postgresql://host/db",
        "rag_timeout_seconds": "1",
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
