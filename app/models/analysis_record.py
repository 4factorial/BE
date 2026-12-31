from datetime import datetime

from sqlalchemy import (
    BigInteger,
    DateTime,
    Identity,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class AnalysisRecord(Base):
    __tablename__ = "notice_analyses"
    __table_args__ = (UniqueConstraint("source_id", "notice_id"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    # crawl 테이블은 크롤러가 실행될 때 만들어지므로 외래 키를 걸지 않는다.
    source_id: Mapped[str] = mapped_column(Text)
    notice_id: Mapped[str] = mapped_column(Text)

    # 분석에 쓴 원문의 해시. crawl.notices의 해시와 다르면 분석 결과를 쓰지 않는다.
    content_hash: Mapped[str | None] = mapped_column(String(64))
    analyzed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    category: Mapped[str | None] = mapped_column(String(50))
    target: Mapped[str | None] = mapped_column(Text)
    application_method: Mapped[str | None] = mapped_column(Text)
    # 원문에 시각이 없으면 한국 시간 0시로 저장하고 has_time을 false로 둔다.
    application_start_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    application_start_has_time: Mapped[bool] = mapped_column(server_default=false())
    application_end_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    application_end_has_time: Mapped[bool] = mapped_column(server_default=false())

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
