from dataclasses import replace

import pytest


def test_list_uses_base_response_and_camel_case(client):
    response = client.get("/api/v1/notices")

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"code", "message", "data"}
    assert body["code"] == "SUCCESS"
    page = body["data"]
    assert {key: page[key] for key in ("page", "size", "totalElements", "totalPages")} == {
        "page": 0,
        "size": 20,
        "totalElements": 2,
        "totalPages": 1,
    }
    first = page["content"][0]
    assert first["postedDate"] == "2026-12-01"
    assert first["applicationEndAt"] == "2026-12-18T00:00:00+09:00"
    assert [item["isApplicationOpen"] for item in page["content"]] == [True, False]


@pytest.mark.parametrize("page", [1, 10**30])
def test_page_after_last_is_empty(client, page):
    response = client.get("/api/v1/notices", params={"page": page})

    assert response.status_code == 200
    assert response.json()["data"]["content"] == []


@pytest.mark.parametrize("params", [{"page": -1}, {"size": 0}, {"size": 101}, {"size": "a"}])
def test_invalid_page_returns_422(client, params):
    response = client.get("/api/v1/notices", params=params)

    assert response.status_code == 422
    assert response.json()["code"] == "COMMON_VALIDATION_FAILED"
    assert response.json()["data"][0]["pointer"] == f"/{next(iter(params))}"


def test_detail(client):
    response = client.get("/api/v1/notices/1")

    assert response.status_code == 200
    assert response.json()["data"]["body"] == "본문"


@pytest.mark.parametrize("path", ["/api/v1/notices/999", "/unknown"])
def test_not_found(client, path):
    response = client.get(path)

    assert response.status_code == 404
    assert response.json()["code"] == "COMMON_NOT_FOUND"
    assert response.json()["data"] is None


def test_unexpected_error_hides_detail(client, notices):
    notices[0] = replace(notices[0], board="secret-value")

    response = client.get("/api/v1/notices")

    assert response.status_code == 500
    assert response.json()["code"] == "COMMON_INTERNAL_ERROR"
    assert "secret" not in response.text
