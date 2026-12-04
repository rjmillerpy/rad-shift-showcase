"""add users.zodiac_sign

Revision ID: z1w2x3y4z5a6
Revises: y0v1w2x3y4z5
Create Date: 2026-12-04 12:00:00.000000

Product roadmap Phase 5, Astrology mode: the sign a user chose to show.
Nullable with no default, so the previous image (which doesn't know the
column) keeps working against the migrated database.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "z1w2x3y4z5a6"
down_revision: Union[str, None] = "y0v1w2x3y4z5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("zodiac_sign", sa.String(length=12), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "zodiac_sign")
