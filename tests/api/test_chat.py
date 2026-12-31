from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.services.rag_client import RagResult


def ask(client: TestClient, question: Any = "신청 가능한 공모전 알려줘") -> Any:
    return client.post("/api/chat", json={"question": question})


def assert_chat_format(body: dict[str, Any]) -> None:
    assert set(body) == {"answer", "sources", "gen_time"}
    assert isinstance(body["answer"], str) and body["answer"]
    assert all(isinstance(source, str) for source in body["sources"])
    assert type(body["gen_time"]) is int and body["gen_time"] >= 0


def test_returns_contest_format(client, rag_client):
    response = ask(client)

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert_chat_format(response.json())
    assert response.json()["answer"] == "신청할 수 있습니다."
    assert response.json()["sources"] == ["https://example.com/notices/1"]
    assert rag_client.calls == [("신청 가능한 공모전 알려줘", date(2026, 12, 18), None)]


def test_contest_api_always_searches_all_boards(client, rag_client):
    response = client.post("/api/chat", json={"question": "공모전", "board": "academic"})

    assert response.status_code == 200
    assert_chat_format(response.json())
    assert rag_client.calls[0][2] is None


def test_sources_keep_order_without_duplicates_or_unknown_ids(client, rag_client):
    rag_client.result = RagResult(answer="답변", notice_ids=[2, 1, 2, 999])

    assert ask(client).json()["sources"] == [
        "https://example.com/notices/2",
        "https://example.com/notices/1",
    ]


def test_no_related_notice_returns_empty_sources(client, rag_client):
    rag_client.result = RagResult(answer="관련 공지를 찾지 못했습니다.", notice_ids=[])

    response = ask(client)

    assert response.status_code == 200
    assert response.json()["sources"] == []


def test_ai_failure_falls_back_to_notices(client, rag_client):
    rag_client.error = RuntimeError("secret upstream detail")

    response = ask(client, "공모전은 언제까지야?")

    assert response.status_code == 200
    assert_chat_format(response.json())
    answer = response.json()["answer"]
    assert "교내 공모전 참가자 모집" in answer
    assert "2026년 12월 1일 ~ 2026년 12월 18일" in answer
    assert "http" not in answer
    assert "secret" not in answer
    assert response.json()["sources"] == ["https://example.com/notices/1"]


def test_ai_timeout_falls_back_to_notices(client, rag_client):
    rag_client.delay_seconds = 5

    response = ask(client)

    assert response.status_code == 200
    assert response.json()["sources"] == ["https://example.com/notices/1"]
    assert 200 <= response.json()["gen_time"] < 2000


def test_ai_failure_without_matching_notice(client, rag_client):
    rag_client.error = RuntimeError()

    response = ask(client, "기숙사 식단")

    assert response.status_code == 200
    assert "찾지 못했습니다" in response.json()["answer"]
    assert response.json()["sources"] == []


def test_database_down_returns_503(client_without_database, rag_client):
    rag_client.error = RuntimeError()

    response = ask(client_without_database)

    assert response.status_code == 503
    assert response.json()["code"] == "COMMON_SERVICE_UNAVAILABLE"
    assert response.json()["data"] is None


def test_question_is_stripped_and_allows_1000_characters(client, rag_client):
    assert ask(client, f"  {'가' * 1000}\n").status_code == 200
    assert rag_client.calls[0][0] == "가" * 1000


@pytest.mark.parametrize(
    ("payload", "code"),
    [
        ({}, "required"),
        ({"question": ""}, "too_short"),
        ({"question": " \n "}, "too_short"),
        ({"question": "가" * 1001}, "too_long"),
        ({"question": 1}, "invalid_type"),
        ({"question": None}, "invalid_type"),
    ],
)
def test_invalid_question_returns_422(client, payload, code):
    response = client.post("/api/chat", json=payload)

    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "COMMON_VALIDATION_FAILED"
    assert [(item["pointer"], item["code"]) for item in body["data"]] == [("/question", code)]
    assert body["data"][0]["detail"]


@pytest.mark.parametrize("content", [b"{", b"\xff\xfe"])
def test_broken_json_returns_400(client, content):
    response = client.post(
        "/api/chat", content=content, headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 400
    assert response.json()["code"] == "COMMON_MALFORMED_REQUEST"
    assert response.json()["data"] is None


def test_content_type_header_is_not_required(client):
    response = client.post("/api/chat", content='{"question": "공모전"}'.encode())

    assert "content-type" not in response.request.headers
    assert response.status_code == 200
