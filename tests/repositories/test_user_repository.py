from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.clock import KST
from app.models import LoginSession, User
from app.repositories.user_repository import UserRepository

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 18, 15, 0, tzinfo=KST)


async def make_user(session, **values):
    user = User(**{"email": "student@kau.kr", "password_hash": "hash"} | values)
    session.add(user)
    await session.flush()
    await session.refresh(user)
    return user


async def test_default_role_is_user_and_unknown_role_is_rejected(session):
    assert (await make_user(session)).role == "USER"

    with pytest.raises(IntegrityError, match="ck_users_role"):
        await make_user(session, email="other@kau.kr", role="admin")


async def test_session_is_valid_until_it_expires(session):
    user = await make_user(session, role="ADMIN")
    repository = UserRepository(session)
    await repository.add_session("a" * 64, user.id, NOW)

    assert await repository.get_by_email("student@kau.kr") is user
    assert await repository.get_by_session("a" * 64, NOW - timedelta(seconds=1)) is user
    assert await repository.get_by_session("a" * 64, NOW) is None
    assert await repository.get_by_session("b" * 64, NOW - timedelta(days=1)) is None


async def test_sessions_are_deleted(session):
    user = await make_user(session)
    repository = UserRepository(session)
    await repository.add_session("expired", user.id, NOW)
    await repository.add_session("first", user.id, NOW + timedelta(days=1))
    await repository.add_session("second", user.id, NOW + timedelta(days=1))

    await repository.delete_expired_sessions(user.id, NOW)
    assert await session.scalar(select(func.count()).select_from(LoginSession)) == 2

    await repository.delete_session("first")
    assert await repository.get_by_session("first", NOW) is None
    assert await repository.get_by_session("second", NOW) is user
