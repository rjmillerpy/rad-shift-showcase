"""posts.blackpill: who marked a post blackpill (author or moderator), else null

Revision ID: b8c9d0e1f2a3
Revises: a7b8c9d0e1f2
Create Date: 2026-12-28
"""

import sqlalchemy as sa

from alembic import op

revision = "b8c9d0e1f2a3"
down_revision = "a7b8c9d0e1f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # A nullable column with no default rewrites no rows, but it needs a brief
    # exclusive lock on posts: give up after 5 s instead of queueing traffic
    # behind a long transaction (run again in a quiet moment if it times out).
    if op.get_bind().dialect.name == "postgresql":
        op.execute("SET LOCAL lock_timeout = '5s'")
    op.add_column("posts", sa.Column("blackpill", sa.String(16), nullable=True))


def downgrade() -> None:
    op.drop_column("posts", "blackpill")
