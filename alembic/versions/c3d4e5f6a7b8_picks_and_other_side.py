"""picks and the other side: pick likes, picks shown, pick settings, other-side shown

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7

Thinking-first design, Phase 4 slice 2 (app/learning/picks_models.py). New
tables only: the previous image keeps working against the migrated database.
"""

import sqlalchemy as sa
from alembic import op

revision = "c3d4e5f6a7b8"
down_revision = "b2c3d4e5f6a7"
branch_labels = None
depends_on = None

USERS = "users.id"


def _user(primary_key: bool = False) -> sa.Column:
    return sa.Column(
        "user_id",
        sa.Integer(),
        sa.ForeignKey(USERS, ondelete="CASCADE"),
        nullable=False,
        primary_key=primary_key,
    )


def upgrade() -> None:
    op.create_table(
        "pick_likes",
        sa.Column("id", sa.Integer(), primary_key=True),
        _user(),
        sa.Column("item_id", sa.String(40), nullable=False),
        sa.Column("at", sa.Integer(), nullable=False),
        sa.UniqueConstraint("user_id", "item_id", name="unique_pick_like"),
    )
    op.create_index("ix_pick_likes_user_id", "pick_likes", ["user_id"])
    op.create_table(
        "picks_shown",
        sa.Column("id", sa.Integer(), primary_key=True),
        _user(),
        sa.Column("day", sa.String(10), nullable=False),
        sa.Column("puzzle_id", sa.String(40), nullable=False),
        sa.Column("story_id", sa.String(40), nullable=False),
        sa.UniqueConstraint("user_id", "day", name="unique_picks_shown_day"),
    )
    op.create_table(
        "pick_settings",
        _user(primary_key=True),
        sa.Column("personal", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_table(
        "other_side_shown",
        _user(primary_key=True),
        sa.Column("day", sa.Integer(), nullable=False),
        sa.Column(
            "post_id",
            sa.Integer(),
            sa.ForeignKey("posts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("fewer_until", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("other_side_shown")
    op.drop_table("pick_settings")
    op.drop_table("picks_shown")
    op.drop_index("ix_pick_likes_user_id", table_name="pick_likes")
    op.drop_table("pick_likes")
