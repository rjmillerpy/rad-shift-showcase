"""add post editing and deletion

Revision ID: d1e2f3a4b5c6
Revises: c0d1e2f3a4b5
Create Date: 2026-12-19 22:30:00.000000

Nullable columns and one new table, so the previous image keeps working
against the migrated database (it would show posts deleted meanwhile).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d1e2f3a4b5c6"
down_revision: str | None = "c0d1e2f3a4b5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("posts", sa.Column("deleted_at", sa.Integer(), nullable=True))
    op.add_column("posts", sa.Column("edited_at", sa.Integer(), nullable=True))
    op.create_index("ix_posts_deleted_at", "posts", ["deleted_at"])
    op.add_column("blog_posts", sa.Column("deleted_at", sa.Integer(), nullable=True))
    op.create_index("ix_blog_posts_deleted_at", "blog_posts", ["deleted_at"])
    op.create_table(
        "post_edits",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "post_id", sa.Integer(), sa.ForeignKey("posts.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("text", sa.String(), nullable=False),
        sa.Column("replaced_at", sa.Integer(), nullable=False),
    )
    op.create_index("ix_post_edits_post_id", "post_edits", ["post_id"])


def downgrade() -> None:
    op.drop_table("post_edits")
    op.drop_index("ix_blog_posts_deleted_at", "blog_posts")
    op.drop_column("blog_posts", "deleted_at")
    op.drop_index("ix_posts_deleted_at", "posts")
    op.drop_column("posts", "edited_at")
    op.drop_column("posts", "deleted_at")
