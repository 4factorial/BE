import asyncio
from collections.abc import Iterator, Sequence
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_notice_repository, get_rag_client
from app.core.clock import KST, now_kst
from app.main import app
from app.models import Board
from app.repositories.notice_repository import Notice
from app.services.rag_client import RagResult

NOW = datetime(2026, 12, 18, 15, 0, tzinfo=KST)


class FakeRagClient:
    def __init__(self) -> None:
        self.result = RagResult(answer="신청할 수 있습니다.", notice_ids=[1])
        self.error: Exception | None = None
        self.delay_seconds = 0.0
        self.calls: list[tuple[str, date, Board | None]] = []

    async def answer(self, question: str, today: date, board: Board | None = None) -> RagResult:
        self.calls.append((question, today, board))
        await asyncio.sleep(self.delay_seconds)
        if self.error is not None:
            raise self.error
        return self.result


class FakeNoticeRepository:
    def __init__(self, notices: list[Notice]) -> None:
        self.notices = notices

    async def count(self) -> int:
        return len(self.notices)

    async def list_recent(self, offset: int, limit: int) -> list[Notice]:
        return self.notices[offset : offset + limit]

    async def get(self, notice_id: int) -> Notice | None:
        return next((notice for notice in self.notices if notice.id == notice_id), None)

    async def get_source_urls(self, notice_ids: Sequence[int]) -> dict[int, str]:
        return {n.id: n.source_url for n in self.notices if n.id in notice_ids}

    async def search_by_title(
        self, keywords: Sequence[str], limit: int, board: Board | None = None
    ) -> list[Notice]:
        return [
            n
            for n in self.notices
            if any(word in n.title for word in keywords) and board in (None, n.board)
        ][:limit]


def make_notice(notice_id: int, title: str, end_at: datetime | None) -> Notice:
    return Notice(
        id=notice_id,
        board="general",
        source_url=f"https://example.com/notices/{notice_id}",
        title=title,
        body="본문",
        published_at="2026-12-01",
        application_start_at=datetime(2026, 12, 1, tzinfo=KST),
        application_end_at=end_at,
    )


@pytest.fixture
def rag_client() -> FakeRagClient:
    return FakeRagClient()


@pytest.fixture
def notices() -> list[Notice]:
    return [
        make_notice(1, "교내 공모전 참가자 모집", datetime(2026, 12, 18, tzinfo=KST)),
        make_notice(2, "겨울 계절학기 수강신청", datetime(2026, 12, 17, tzinfo=KST)),
    ]


@pytest.fixture
def client(rag_client: FakeRagClient, notices: list[Notice]) -> Iterator[TestClient]:
    app.dependency_overrides = {
        get_rag_client: lambda: rag_client,
        get_notice_repository: lambda: FakeNoticeRepository(notices),
        now_kst: lambda: NOW,
    }
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client
    app.dependency_overrides = {}


@pytest.fixture
def client_without_database(rag_client: FakeRagClient) -> Iterator[TestClient]:
    app.dependency_overrides = {get_rag_client: lambda: rag_client}
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client
    app.dependency_overrides = {}
