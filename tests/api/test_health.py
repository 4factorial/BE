from app.api.dependencies import get_session
from app.main import app


class FakeSession:
    async def execute(self, statement: object) -> None:
        return None


def test_health_ok(client):
    app.dependency_overrides[get_session] = FakeSession

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_returns_503_when_database_is_down(client_without_database):
    response = client_without_database.get("/health")

    assert response.status_code == 503
    assert response.json()["code"] == "COMMON_SERVICE_UNAVAILABLE"
