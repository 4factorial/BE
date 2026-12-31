import asyncio
from datetime import datetime, timedelta
from hashlib import sha256

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import (
    get_conversation_repository,
    get_session,
    get_user_repository,
    now_kst,
)
from app.core.clock import KST
from app.main import app
from app.models import User
from app.services import auth_service
from app.services.auth_service import MAX_PENDING_LOGINS, password_hasher

NOW = datetime(2026, 12, 18, 15, 0, tzinfo=KST)
LOGIN = "/api/v1/auth/login"
LOGOUT = "/api/v1/auth/logout"
ME = "/api/v1/auth/me"
CLEANUP = "/api/v1/admin/expired-conversations"
PASSWORD = "test-password"


class FakeSession:
    async def commit(self):
        return None


class FakeUserRepository:
    def __init__(self):
        password_hash = password_hasher.hash(PASSWORD)
        self.users = [
            User(
                id=number,
                email=f"{name}@kau.kr",
                password_hash=password_hash,
                role=role,
                email_verified_at=verified_at,
            )
            for number, (name, role, verified_at) in enumerate(
                [("admin", "ADMIN", NOW), ("student", "USER", NOW), ("unverified", "ADMIN", None)],
                start=1,
            )
        ]
        self.sessions = {}

    async def get_by_email(self, email):
        return next((user for user in self.users if user.email == email), None)

    async def get_by_session(self, token_hash, now):
        user_id, expires_at = self.sessions.get(token_hash, (None, now))
        if expires_at <= now:
            return None
        return next(user for user in self.users if user.id == user_id)

    async def add_session(self, token_hash, user_id, expires_at):
        self.sessions[token_hash] = (user_id, expires_at)

    async def delete_session(self, token_hash):
        self.sessions.pop(token_hash, None)

    async def delete_expired_sessions(self, user_id, now):
        return None


class FakeConversationRepository:
    def __init__(self):
        self.cutoffs = []

    async def delete_anonymous_before(self, cutoff):
        self.cutoffs.append(cutoff)
        return 4


@pytest.fixture
def users(client):
    users = FakeUserRepository()
    app.dependency_overrides[get_session] = FakeSession
    app.dependency_overrides[get_user_repository] = lambda: users
    return users


@pytest.fixture
def conversations(client):
    conversations = FakeConversationRepository()
    app.dependency_overrides[get_conversation_repository] = lambda: conversations
    return conversations


@pytest.fixture
def browser(users, conversations):
    # 로그인 쿠키가 Secure라서 https 주소여야 다음 요청에 실린다.
    return TestClient(app, base_url="https://testserver", raise_server_exceptions=False)


def login(browser, name="admin", password=PASSWORD):
    return browser.post(LOGIN, json={"email": f"{name}@kau.kr", "password": password})


def test_admin_deletes_expired_conversations(browser, conversations):
    assert login(browser).status_code == 200

    response = browser.delete(CLEANUP)

    assert response.status_code == 200
    assert response.json()["data"] == {"deletedCount": 4}
    assert conversations.cutoffs == [NOW - timedelta(days=3)]


@pytest.mark.parametrize("cookie", [None, "forged-token"])
def test_cleanup_without_login_returns_401(browser, conversations, cookie):
    headers = {"Cookie": f"session_token={cookie}"} if cookie else {}

    response = browser.delete(CLEANUP, headers=headers)

    assert response.status_code == 401
    assert response.json()["code"] == "COMMON_UNAUTHORIZED"
    assert conversations.cutoffs == []


def test_cleanup_by_normal_user_returns_403(browser, conversations):
    assert login(browser, "student").json()["data"]["role"] == "USER"

    response = browser.delete(CLEANUP)

    assert response.status_code == 403
    assert response.json()["code"] == "COMMON_FORBIDDEN"
    assert conversations.cutoffs == []


def test_login_sets_protected_cookie_and_stores_only_token_hash(browser, users):
    response = login(browser, " ADMIN")

    assert response.status_code == 200
    assert response.json()["data"] == {"email": "admin@kau.kr", "role": "ADMIN"}
    cookie = response.headers["set-cookie"]
    assert all(part in cookie for part in ("HttpOnly", "Secure", "SameSite=lax", "Max-Age=86400"))
    token = response.cookies["session_token"]
    assert token not in response.text
    assert users.sessions == {
        sha256(token.encode()).hexdigest(): (1, NOW + timedelta(days=1)),
    }


@pytest.mark.parametrize(
    ("name", "password"),
    [("admin", "wrong"), ("nobody", PASSWORD), ("unverified", PASSWORD)],
)
def test_login_failures_look_the_same(browser, name, password):
    response = login(browser, name, password)

    assert response.status_code == 401
    assert response.json() == {
        "code": "COMMON_UNAUTHORIZED",
        "message": "이메일 또는 비밀번호가 올바르지 않습니다.",
        "data": None,
    }
    assert "set-cookie" not in response.headers


@pytest.mark.anyio
async def test_excess_logins_are_rejected_without_waiting(users, monkeypatch):
    all_arrived, released = asyncio.Barrier(MAX_PENDING_LOGINS + 1), asyncio.Event()

    async def find_nobody_after_release(email):
        await all_arrived.wait()
        await released.wait()

    # 세마포어는 처음 기다린 이벤트 루프에 묶이므로 이 테스트에서 쓸 것을 따로 만든다.
    monkeypatch.setattr(auth_service, "hash_slots", asyncio.Semaphore(2))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="https://testserver"
    ) as browser:
        with monkeypatch.context() as patch:
            patch.setattr(users, "get_by_email", find_nobody_after_release)
            pending = [
                asyncio.create_task(login(browser, "nobody")) for _ in range(MAX_PENDING_LOGINS)
            ]
            await all_arrived.wait()
            rejected = await asyncio.wait_for(login(browser), timeout=1)
            released.set()
            accepted = await asyncio.gather(*pending)
        after = await login(browser)

    assert rejected.status_code == 429
    assert rejected.json()["code"] == "COMMON_TOO_MANY_REQUESTS"
    assert [response.status_code for response in accepted] == [401] * MAX_PENDING_LOGINS
    assert after.status_code == 200


def test_broken_password_hash_cannot_log_in(browser, users):
    users.users[0].password_hash = "plain-text"

    assert login(browser, password="plain-text").status_code == 401


@pytest.mark.parametrize(("name", "role"), [("admin", "ADMIN"), ("student", "USER")])
def test_me_returns_logged_in_user(browser, name, role):
    login(browser, name)

    response = browser.get(ME)

    assert response.status_code == 200
    assert response.json()["data"] == {"email": f"{name}@kau.kr", "role": role}


@pytest.mark.parametrize("headers", [{}, {"Cookie": "session_token=forged-token"}])
def test_me_without_login_returns_401(browser, headers):
    response = browser.get(ME, headers=headers)

    assert response.status_code == 401
    assert response.json()["code"] == "COMMON_UNAUTHORIZED"


def test_me_returns_401_after_logout_or_expiry(browser):
    login(browser)
    browser.post(LOGOUT)
    assert browser.get(ME).status_code == 401

    login(browser)
    app.dependency_overrides[now_kst] = lambda: NOW + timedelta(days=1)
    assert browser.get(ME).status_code == 401


def test_session_expires_after_one_day(browser):
    login(browser)

    app.dependency_overrides[now_kst] = lambda: NOW + timedelta(days=1)

    assert browser.delete(CLEANUP).status_code == 401


def test_logout_invalidates_token(browser):
    token = login(browser).cookies["session_token"]

    response = browser.post(LOGOUT)

    assert response.status_code == 204
    assert "session_token" not in browser.cookies
    reused = browser.delete(CLEANUP, headers={"Cookie": f"session_token={token}"})
    assert reused.status_code == 401
    assert browser.post(LOGOUT).status_code == 204


@pytest.mark.parametrize(
    ("payload", "pointer"),
    [
        ({"password": "secret-value"}, "/email"),
        ({"email": "admin@kau.kr", "password": ""}, "/password"),
        ({"email": "admin@kau.kr", "password": "secret-value" * 20}, "/password"),
    ],
)
def test_invalid_login_input_returns_422(browser, payload, pointer):
    response = browser.post(LOGIN, json=payload)

    assert response.status_code == 422
    assert [error["pointer"] for error in response.json()["data"]] == [pointer]
    assert "secret-value" not in response.text
