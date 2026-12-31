"""사용자 역할 컬럼 추가

Revision ID: b8d24e6f9c31
Revises: a3f19c5e7b20
Create Date: 2026-12-31 04:30:00+09:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b8d24e6f9c31"
down_revision: str | None = "a3f19c5e7b20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("role", sa.String(length=20), server_default=sa.text("'USER'"), nullable=False),
    )
    op.create_check_constraint(op.f("ck_users_role"), "users", "role IN ('USER', 'ADMIN')")


def downgrade() -> None:
    op.drop_constraint(op.f("ck_users_role"), "users", type_="check")
    op.drop_column("users", "role")
