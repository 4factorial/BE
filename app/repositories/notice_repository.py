from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from functools import reduce
from operator import add
from typing import Any

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from app.models.analysis_record import AnalysisRecord
from app.models.crawl_notice import Board, CrawlNotice, CrawlStatus

IS_VISIBLE = CrawlNotice.status.in_([CrawlStatus.OK, CrawlStatus.REVIEW_REQUIRED])
IS_SAME_NOTICE = and_(
    AnalysisRecord.source_id == CrawlNotice.source_id,
    AnalysisRecord.notice_id == CrawlNotice.notice_id,
)


@dataclass(frozen=True, slots=True, kw_only=True)
class Notice:
    id: int | None
    board: str
    title: str
    source_url: str
    published_at: str | None
    body: str = ""
    attachment_text: str | None = None
    category: str | None = None
    target: str | None = None
    application_method: str | None = None
    application_start_at: datetime | None = None
    application_start_has_time: bool = False
    application_end_at: datetime | None = None
    application_end_has_time: bool = False


class NoticeRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def count(self) -> int:
        statement = (
            select(func.count())
            .select_from(CrawlNotice)
            .join(AnalysisRecord, IS_SAME_NOTICE)
            .where(IS_VISIBLE)
        )
        return await self._session.scalar(statement) or 0

    async def list_recent(self, offset: int, limit: int) -> list[Notice]:
        statement = (
            select(CrawlNotice, AnalysisRecord)
            .join(AnalysisRecord, IS_SAME_NOTICE)
            .where(IS_VISIBLE)
            .order_by(CrawlNotice.published_at.desc().nulls_last(), AnalysisRecord.id.desc())
            .offset(offset)
            .limit(limit)
        )
        rows = await self._session.execute(statement)
        return [to_notice(crawled, record) for crawled, record in rows]

    async def get(self, notice_id: int) -> Notice | None:
        statement = (
            select(CrawlNotice, AnalysisRecord)
            .join(AnalysisRecord, IS_SAME_NOTICE)
            .where(IS_VISIBLE, AnalysisRecord.id == notice_id)
            .options(undefer(CrawlNotice.payload))
        )
        row = (await self._session.execute(statement)).one_or_none()
        if row is None:
            return None
        crawled, record = row
        return replace(
            to_notice(crawled, record),
            body=crawled.payload.get("content") or "",
            attachment_text=extract_attachment_text(crawled.payload),
        )

    async def get_source_urls(self, notice_ids: Sequence[int]) -> dict[int, str]:
        statement = (
            select(AnalysisRecord.id, CrawlNotice.source_url)
            .join(CrawlNotice, IS_SAME_NOTICE)
            .where(IS_VISIBLE, AnalysisRecord.id.in_(notice_ids))
        )
        rows = await self._session.execute(statement)
        return {notice_id: source_url for notice_id, source_url in rows}

    async def search_by_title(
        self, keywords: Sequence[str], limit: int, board: Board | None = None
    ) -> list[Notice]:
        if not keywords:
            return []
        matches = [CrawlNotice.title.icontains(keyword, autoescape=True) for keyword in keywords]
        match_count = reduce(add, (case((match, 1), else_=0) for match in matches))
        statement = (
            select(CrawlNotice, AnalysisRecord)
            .outerjoin(AnalysisRecord, IS_SAME_NOTICE)
            .where(IS_VISIBLE, or_(*matches))
            .order_by(
                match_count.desc(),
                CrawlNotice.published_at.desc().nulls_last(),
                CrawlNotice.notice_id.desc(),
            )
            .limit(limit)
        )
        if board is not None:
            statement = statement.where(CrawlNotice.category == board)
        rows = await self._session.execute(statement)
        return [to_notice(crawled, record) for crawled, record in rows]

    async def register_new(self) -> int:
        unregistered = (
            select(CrawlNotice.source_id, CrawlNotice.notice_id)
            .outerjoin(AnalysisRecord, IS_SAME_NOTICE)
            .where(IS_VISIBLE, AnalysisRecord.id.is_(None))
            .order_by(
                CrawlNotice.published_at,
                func.length(CrawlNotice.notice_id),
                CrawlNotice.notice_id,
            )
        )
        statement = (
            insert(AnalysisRecord)
            .from_select(["source_id", "notice_id"], unregistered)
            .on_conflict_do_nothing()
            .returning(AnalysisRecord.id)
        )
        return len((await self._session.scalars(statement)).all())


def to_notice(crawled: CrawlNotice, record: AnalysisRecord | None) -> Notice:
    notice = Notice(
        id=record.id if record else None,
        board=crawled.category,
        title=crawled.title,
        source_url=crawled.source_url,
        published_at=crawled.published_at,
    )
    if record is None or record.content_hash != crawled.content_hash:
        return notice
    return replace(
        notice,
        category=record.category,
        target=record.target,
        application_method=record.application_method,
        application_start_at=record.application_start_at,
        application_start_has_time=record.application_start_has_time,
        application_end_at=record.application_end_at,
        application_end_has_time=record.application_end_has_time,
    )


def extract_attachment_text(payload: Mapping[str, Any]) -> str | None:
    texts = (
        (attachment.get("extracted") or {}).get("text")
        for attachment in payload.get("attachments") or []
    )
    return "\n\n".join(text for text in texts if text) or None
