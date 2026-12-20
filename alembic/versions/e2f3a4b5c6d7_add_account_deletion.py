"""add account deletion

Revision ID: e2f3a4b5c6d7
Revises: d1e2f3a4b5c6
Create Date: 2026-12-20 15:00:00.000000

Two nullable columns, so the previous image keeps working against the
migrated database.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e2f3a4b5c6d7"
down_revision: str | None = "d1e2f3a4b5c6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("deletion_requested_at", sa.Integer(), nullable=True))
    op.add_column("users", sa.Column("deleted_at", sa.Integer(), nullable=True))
    op.create_index("ix_users_deletion_requested_at", "users", ["deletion_requested_at"])


def downgrade() -> None:
    op.drop_index("ix_users_deletion_requested_at", table_name="users")
    op.drop_column("users", "deleted_at")
    op.drop_column("users", "deletion_requested_at")
