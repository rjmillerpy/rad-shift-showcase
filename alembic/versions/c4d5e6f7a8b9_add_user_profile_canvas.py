"""add users.profile_canvas_html and profile_canvas_css

Revision ID: c4d5e6f7a8b9
Revises: b3c4d5e6f7a8
Create Date: 2026-12-12 12:00:00.000000

The profile canvas: a user's own HTML and CSS, stored as written and shown
cleaned in a sandboxed frame (app/profile/canvas.py). Nullable, so the
previous image keeps working against the migrated database.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c4d5e6f7a8b9"
down_revision: Union[str, None] = "b3c4d5e6f7a8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("profile_canvas_html", sa.Text(), nullable=True))
    op.add_column("users", sa.Column("profile_canvas_css", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "profile_canvas_css")
    op.drop_column("users", "profile_canvas_html")
