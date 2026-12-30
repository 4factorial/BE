import os
from collections.abc import AsyncIterator

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.models import Base, CrawlBase

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "").replace(
    "postgresql://", "postgresql+asyncpg://", 1
)


@pytest.fixture
async def session() -> AsyncIterator[AsyncSession]:
    if not TEST_DATABASE_URL:
        pytest.skip("TEST_DATABASE_URL이 없음")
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
