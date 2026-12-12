"""add users.dunk_mode and dunks_seen

Revision ID: d5e6f7a8b9c0
Revises: c4d5e6f7a8b9
Create Date: 2026-12-12 15:00:00.000000

Dunk mode (Phase 6): off for everyone until they turn it on. The server
default fills existing rows, so the previous image keeps working.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d5e6f7a8b9c0"
down_revision: Union[str, None] = "c4d5e6f7a8b9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("dunk_mode", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("users", sa.Column("dunks_seen", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "dunks_seen")
    op.drop_column("users", "dunk_mode")
