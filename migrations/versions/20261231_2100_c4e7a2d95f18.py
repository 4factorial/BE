"""대화방 북마크 컬럼 추가

Revision ID: c4e7a2d95f18
Revises: b8d24e6f9c31
Create Date: 2026-12-31 21:00:00+09:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c4e7a2d95f18"
down_revision: str | None = "b8d24e6f9c31"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "conversations",
        sa.Column("is_bookmarked", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("conversations", "is_bookmarked")
