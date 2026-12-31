from enum import StrEnum
from typing import Any

from sqlalchemy import MetaData, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Board(StrEnum):
    GENERAL = "general"
    ACADEMIC = "academic"


class CrawlStatus(StrEnum):
    OK = "ok"
    REVIEW_REQUIRED = "review_required"
    PRIVACY_REVIEW = "privacy_review"
    UNAVAILABLE = "unavailable"


# crawl 스키마는 크롤러 레포지토리가 만들고 관리한다.
# Alembic 대상에서 빠지도록 메타데이터를 분리하고, 이 서버에서는 읽기만 한다.
class CrawlBase(DeclarativeBase):
    metadata = MetaData(schema="crawl")


class CrawlNotice(CrawlBase):
    __tablename__ = "notices"

    source_id: Mapped[str] = mapped_column(Text, primary_key=True)
    notice_id: Mapped[str] = mapped_column(Text, primary_key=True)
    category: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    source_url: Mapped[str] = mapped_column(Text)
    published_at: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, deferred=True)
