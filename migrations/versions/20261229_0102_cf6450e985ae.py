"""공지당 임베딩 컬럼 제거

Revision ID: cf6450e985ae
Revises: d14d78c444c3
Create Date: 2026-12-29 01:02:41.283738+09:00
"""

from collections.abc import Sequence

import pgvector.sqlalchemy
import sqlalchemy as sa
from alembic import op

revision: str = "cf6450e985ae"
down_revision: str | None = "d14d78c444c3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_column("notice_analyses", "embedding")


def downgrade() -> None:
    op.add_column(
        "notice_analyses",
        sa.Column(
            "embedding",
            pgvector.sqlalchemy.vector.VECTOR(dim=1024),
            autoincrement=False,
            nullable=True,
        ),
    )
