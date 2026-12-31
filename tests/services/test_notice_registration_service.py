import asyncio
import logging

import pytest
from sqlalchemy.exc import ProgrammingError

from app.services import notice_registration_service
from app.services.notice_registration_service import (
    NoticeRegistrationService,
    register_notices_periodically,
)

pytestmark = pytest.mark.anyio


class FakeSession:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None


class UndefinedTableError(Exception):
    sqlstate = "42P01"


async def run(monkeypatch, *results):
    remaining = list(results)

    async def register_new_notices(self):
        result = remaining.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    async def stop_when_finished(seconds):
        if not remaining:
            raise asyncio.CancelledError

    monkeypatch.setattr(NoticeRegistrationService, "register_new_notices", register_new_notices)
    monkeypatch.setattr(notice_registration_service.asyncio, "sleep", stop_when_finished)
    with pytest.raises(asyncio.CancelledError):
        await register_notices_periodically(FakeSession)


async def test_failure_does_not_stop_next_registration(monkeypatch, caplog):
    caplog.set_level(logging.INFO)

    await run(monkeypatch, OSError(), 2, 0)

    assert [(record.levelname, record.getMessage()) for record in caplog.records] == [
        ("WARNING", "공지 등록 실패, 다음 주기에 다시 시도"),
        ("INFO", "새 공지 2건 등록"),
    ]


async def test_missing_crawl_table_is_not_an_error(monkeypatch, caplog):
    caplog.set_level(logging.INFO)

    await run(monkeypatch, ProgrammingError("SELECT", {}, UndefinedTableError()))

    assert [record.levelname for record in caplog.records] == ["INFO"]
