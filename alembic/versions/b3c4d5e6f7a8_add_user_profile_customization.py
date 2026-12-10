"""add users.banner_url, profile_theme and top_friend_ids

Revision ID: b3c4d5e6f7a8
Revises: a2b3c4d5e6f7
Create Date: 2026-12-10 12:00:00.000000

Phase 6's profile page editor. All nullable, so the previous image, which
doesn't know these columns, keeps working against the migrated database.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b3c4d5e6f7a8"
down_revision: Union[str, None] = "a2b3c4d5e6f7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("banner_url", sa.String(), nullable=True))
    op.add_column("users", sa.Column("profile_theme", sa.JSON(), nullable=True))
    op.add_column("users", sa.Column("top_friend_ids", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "top_friend_ids")
    op.drop_column("users", "profile_theme")
    op.drop_column("users", "banner_url")
