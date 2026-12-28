import os
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.clock import KST
from app.models import AnalysisRecord, Base, CrawlBase, CrawlNotice
from app.repositories.notice_repository import (
    NoticeRepository,
    extract_attachment_text,
    to_notice,
)
from app.services.analysis_service import AnalysisService

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "").replace(
    "postgresql://", "postgresql+asyncpg://", 1
)
needs_database = pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL이 없음")


def make_crawled(seq: int, title: str = "공모전", **values: Any) -> CrawlNotice:
    defaults = {
        "source_id": "kau-main",
        "notice_id": f"general:{seq}",
        "category": "general",
        "title": title,
        "source_url": f"https://example.com/{seq}",
        "published_at": "2026-12-01",
        "status": "ok",
        "content_hash": "hash",
        "payload": {"content": "본문"},
    }
    return CrawlNotice(**defaults | values)


def make_record(content_hash: str | None) -> AnalysisRecord:
    return AnalysisRecord(
        id=7,
        content_hash=content_hash,
        target="재학생",
        application_start_has_time=False,
        application_end_at=datetime(2026, 12, 18, tzinfo=KST),
        application_end_has_time=False,
    )


def test_analysis_of_current_content_is_used():
    notice = to_notice(make_crawled(1), make_record("hash"))

    assert (notice.id, notice.target) == (7, "재학생")
    assert notice.application_end_at is not None


@pytest.mark.parametrize("content_hash", ["old-hash", None])
def test_outdated_or_missing_analysis_is_ignored(content_hash):
    notice = to_notice(make_crawled(1), make_record(content_hash))

    assert notice.id == 7
    assert notice.target is None
    assert notice.application_end_at is None


def test_attachment_text_skips_failed_attachments():
    payload = {
        "attachments": [
            {"parse_status": "ok", "extracted": {"text": "첨부 1"}},
            {"parse_status": "unsupported"},
            {"parse_status": "review_required", "extracted": {"text": ""}},
            {"parse_status": "ok", "extracted": {"text": "첨부 2"}},
        ]
    }

    assert extract_attachment_text(payload) == "첨부 1\n\n첨부 2"
    assert extract_attachment_text({"attachments": []}) is None


@pytest.fixture
async def session() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    async with engine.connect() as connection:
        transaction = await connection.begin()
        await connection.execute(text("CREATE SCHEMA crawl"))
        await connection.run_sync(CrawlBase.metadata.create_all)
        await connection.run_sync(Base.metadata.create_all)
        async with AsyncSession(
            connection, join_transaction_mode="create_savepoint", expire_on_commit=False
        ) as test_session:
            yield test_session
        await transaction.rollback()
    await engine.dispose()


async def save_and_register(session: AsyncSession, *notices: CrawlNotice) -> int:
    session.add_all(notices)
    await session.commit()
    return await AnalysisService(session, NoticeRepository(session)).register_new_notices()


@needs_database
@pytest.mark.anyio
async def test_registering_twice_does_not_duplicate(session):
    repository = NoticeRepository(session)

    assert await save_and_register(session, make_crawled(1), make_crawled(2)) == 2
    first_ids = [notice.id for notice in await repository.list_recent(0, 10)]
    assert await save_and_register(session, make_crawled(3)) == 1
    assert await save_and_register(session) == 0

    assert await repository.count() == 3
    assert [notice.id for notice in await repository.list_recent(1, 10)] == first_ids


@needs_database
@pytest.mark.anyio
async def test_list_is_ordered_by_posted_date_then_id(session):
    await save_and_register(
        session,
        make_crawled(100, "C"),
        make_crawled(99, "B"),
        make_crawled(200, "A", published_at="2026-11-01"),
        make_crawled(1, "D", published_at="2026-12-02"),
    )
    repository = NoticeRepository(session)

    assert [n.title for n in await repository.list_recent(0, 10)] == ["D", "C", "B", "A"]
    assert [n.title for n in await repository.list_recent(1, 2)] == ["C", "B"]


@needs_database
@pytest.mark.anyio
async def test_hidden_notices_never_appear(session):
    await save_and_register(
        session, make_crawled(1, "공모전 확인 필요", status="review_required"), make_crawled(2)
    )
    ids = list(await session.scalars(select(AnalysisRecord.id)))
    await session.execute(
        update(CrawlNotice).where(CrawlNotice.notice_id == "general:2").values(status="unavailable")
    )
    session.add(make_crawled(3, status="privacy_review"))
    repository = NoticeRepository(session)

    assert await repository.register_new() == 0
    assert await repository.count() == 1
    assert [n.title for n in await repository.list_recent(0, 10)] == ["공모전 확인 필요"]
    assert [n.title for n in await repository.search_by_title(["공모전"], 10)] == [
        "공모전 확인 필요"
    ]
    assert list((await repository.get_source_urls(ids)).values()) == ["https://example.com/1"]
    assert [notice_id for notice_id in ids if await repository.get(notice_id)] == [min(ids)]


@needs_database
@pytest.mark.anyio
async def test_search_finds_unregistered_notices_and_escapes_wildcards(session):
    session.add_all(
        [
            make_crawled(1, "교내 공모전"),
            make_crawled(2, "공모전", published_at="2026-12-09"),
            make_crawled(3, "장학금"),
        ]
    )
    await session.flush()
    repository = NoticeRepository(session)

    found = await repository.search_by_title(["교내", "공모전"], 10)

    assert [(notice.id, notice.title) for notice in found] == [
        (None, "교내 공모전"),
        (None, "공모전"),
    ]
    assert await repository.search_by_title(["%"], 10) == []
    assert await repository.search_by_title([], 10) == []
