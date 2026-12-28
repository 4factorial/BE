from datetime import date, datetime

from app.models.crawl_notice import Board
from app.schemas.common import CamelModel


class NoticeSummary(CamelModel):
    id: int
    board: Board
    title: str
    posted_date: date | None
    source_url: str
    category: str | None
    application_start_at: datetime | None
    application_start_has_time: bool
    application_end_at: datetime | None
    application_end_has_time: bool
    is_application_open: bool | None


class NoticeDetail(NoticeSummary):
    body: str
    attachment_text: str | None
    target: str | None
    application_method: str | None
