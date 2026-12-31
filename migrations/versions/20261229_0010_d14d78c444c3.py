"""공지 분석 결과 테이블 생성

Revision ID: d14d78c444c3
Revises:
Create Date: 2026-12-29 00:10:21.741344+09:00
"""

from collections.abc import Sequence

import pgvector.sqlalchemy
import sqlalchemy as sa
from alembic import op

revision: str = "d14d78c444c3"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "notice_analyses",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("source_id", sa.Text(), nullable=False),
        sa.Column("notice_id", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=True),
        sa.Column("analyzed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("category", sa.String(length=50), nullable=True),
        sa.Column("target", sa.Text(), nullable=True),
        sa.Column("application_method", sa.Text(), nullable=True),
        sa.Column("application_start_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "application_start_has_time",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("application_end_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "application_end_has_time",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("embedding", pgvector.sqlalchemy.vector.VECTOR(dim=1024), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notice_analyses")),
        sa.UniqueConstraint(
            "source_id", "notice_id", name=op.f("uq_notice_analyses_source_id_notice_id")
        ),
    )


def downgrade() -> None:
    op.drop_table("notice_analyses")
