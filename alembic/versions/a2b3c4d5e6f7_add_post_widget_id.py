"""add posts.widget_id

Revision ID: a2b3c4d5e6f7
Revises: z1w2x3y4z5a6
Create Date: 2026-12-04 15:00:00.000000

A store widget shared in a post, played inside it. Nullable, set to null
if the widget is deleted; the previous image doesn't know the column and
keeps working against the migrated database.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a2b3c4d5e6f7"
down_revision: Union[str, None] = "z1w2x3y4z5a6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("posts", sa.Column("widget_id", sa.Integer(), nullable=True))
    op.create_foreign_key("fk_posts_widget_id", "posts", "widgets", ["widget_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    op.drop_constraint("fk_posts_widget_id", "posts", type_="foreignkey")
    op.drop_column("posts", "widget_id")
