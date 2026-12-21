"""posts shown in the home feed, and an index of posts by engagement

Revision ID: d7e8f9a0b1c2
Revises: c6d7e8f9a0b1

The home feed now scores only the newest posts plus the most-engaged older ones
the reader hasn't been shown (app/posts/candidates.py). post_seen records what
was shown; ix_posts_engagement finds the most-engaged posts without reading the
whole table. Its expression must match candidates.ENGAGEMENT_SQL. Additive: the
previous image keeps working.
"""

import sqlalchemy as sa
from alembic import op

revision = "d7e8f9a0b1c2"
down_revision = "c6d7e8f9a0b1"
branch_labels = None
depends_on = None

ENGAGEMENT = (
    "(coalesce(likes, 0) + coalesce(reposts, 0) + coalesce(shares, 0)"
    " + coalesce(saves, 0) + coalesce(laughs, 0))"
)


def upgrade() -> None:
    op.create_table(
        "post_seen",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column(
            "post_id",
            sa.Integer(),
            sa.ForeignKey("posts.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("seen_at", sa.Integer(), nullable=False),
    )
    op.create_index("ix_post_seen_post_id", "post_seen", ["post_id"])
    op.create_index("ix_post_seen_seen_at", "post_seen", ["seen_at"])
    op.execute(
        f"CREATE INDEX ix_posts_engagement ON posts ({ENGAGEMENT} DESC, id DESC)"
        " WHERE NOT is_draft AND NOT is_reply"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_posts_engagement")
    op.drop_index("ix_post_seen_seen_at", table_name="post_seen")
    op.drop_index("ix_post_seen_post_id", table_name="post_seen")
    op.drop_table("post_seen")
