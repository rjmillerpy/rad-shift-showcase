"""add users.appearance_settings

Revision ID: b9c0d1e2f3a4
Revises: a8b9c0d1e2f3
Create Date: 2026-12-19 12:00:00.000000

Frontend revamp batch 0: the Soft Touch material and colour theme a person
chose, saved on the account so it follows them across devices. Nullable JSON
with no default, so the previous image (which doesn't know the column) keeps
working against the migrated database.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b9c0d1e2f3a4"
down_revision: str | None = "a8b9c0d1e2f3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("appearance_settings", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "appearance_settings")
