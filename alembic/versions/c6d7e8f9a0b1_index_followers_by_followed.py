"""index followers by the person followed

Revision ID: c6d7e8f9a0b1
Revises: b5c6d7e8f9a0

The primary key (follower_id, followed_id) answers "whom does X follow" but
not "who follows X", so every follower count read the whole table: 125 ms on
average at 500,000 follows in the load test. Additive: the previous image
keeps working.
"""

from alembic import op

revision = "c6d7e8f9a0b1"
down_revision = "b5c6d7e8f9a0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_followers_followed_id", "followers", ["followed_id"])


def downgrade() -> None:
    op.drop_index("ix_followers_followed_id", table_name="followers")
