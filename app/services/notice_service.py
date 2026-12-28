import re
from datetime import date, datetime

from app.core.clock import KST
from app.core.exceptions import NotFoundError
from app.models.crawl_notice import Board
from app.repositories.notice_repository import Notice, NoticeRepository
from app.schemas.common import Page
from app.schemas.notice import NoticeDetail, NoticeSummary

DATE_PATTERN = re.compile(r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})")


def is_application_open(
    start_at: datetime | None,
    end_at: datetime | None,
    end_has_time: bool,
    now: datetime,
) -> bool | None:
    if start_at is not None and now < start_at:
        return False
    if end_at is None:
        return None
    if end_has_time:
        return now <= end_at
    return now.astimezone(KST).date() <= end_at.astimezone(KST).date()


class NoticeService:
    def __init__(self, notices: NoticeRepository) -> None:
        self._notices = notices

    async def list_notices(self, page: int, size: int, now: datetime) -> Page[NoticeSummary]:
        total = await self._notices.count()
        offset = page * size
        notices = await self._notices.list_recent(offset, size) if offset < total else []
        return Page[NoticeSummary](
            content=[_to_summary(notice, now) for notice in notices],
            page=page,
            size=size,
            total_elements=total,
            total_pages=-(-total // size),
        )

    async def get_notice(self, notice_id: int, now: datetime) -> NoticeDetail:
        notice = await self._notices.get(notice_id)
        if notice is None:
            raise NotFoundError("공지를 찾을 수 없습니다.")
        return NoticeDetail(
            **_to_summary(notice, now).model_dump(),
            body=notice.body,
            attachment_text=notice.attachment_text,
            target=notice.target,
            application_method=notice.application_method,
        )


def parse_posted_date(value: str | None) -> date | None:
    match = DATE_PATTERN.match(value or "")
    if match is None:
        return None
    try:
        return date(*map(int, match.groups()))
    except ValueError:
        return None


def _to_summary(notice: Notice, now: datetime) -> NoticeSummary:
    return NoticeSummary(
        id=notice.id,
        board=Board(notice.board),
        title=notice.title,
        posted_date=parse_posted_date(notice.published_at),
        source_url=notice.source_url,
        category=notice.category,
        application_start_at=_to_kst(notice.application_start_at),
        application_start_has_time=notice.application_start_has_time,
        application_end_at=_to_kst(notice.application_end_at),
        application_end_has_time=notice.application_end_has_time,
        is_application_open=is_application_open(
            notice.application_start_at,
            notice.application_end_at,
            notice.application_end_has_time,
            now,
        ),
    )


def _to_kst(value: datetime | None) -> datetime | None:
    return value.astimezone(KST) if value else None
