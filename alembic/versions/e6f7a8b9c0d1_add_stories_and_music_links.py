"""add stories, story views, reports.story_id, users.music_links and profile_song

Revision ID: e6f7a8b9c0d1
Revises: d5e6f7a8b9c0
Create Date: 2026-12-12 17:00:00.000000

Phase 6 step 4. New tables and nullable columns only, so the previous
image keeps working against the upgraded database.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e6f7a8b9c0d1"
down_revision: Union[str, None] = "d5e6f7a8b9c0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "stories",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("text", sa.String(280), nullable=True),
        sa.Column("background", sa.String(20), nullable=False),
        sa.Column("image_url", sa.String(500), nullable=True),
        sa.Column(
            "widget_id",
            sa.Integer(),
            sa.ForeignKey("widgets.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.Integer(), nullable=False),
        sa.Column("removed_at", sa.Integer(), nullable=True),
    )
    op.create_index("ix_stories_user_id", "stories", ["user_id"])
    op.create_index("ix_stories_expires_at", "stories", ["expires_at"])
    op.create_table(
        "story_views",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "story_id",
            sa.Integer(),
            sa.ForeignKey("stories.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "viewer_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("unix_timestamp", sa.Integer(), nullable=False),
        sa.UniqueConstraint("story_id", "viewer_id", name="uq_story_view"),
    )
    op.create_index("ix_story_views_story_id", "story_views", ["story_id"])
    op.add_column(
        "reports",
        sa.Column(
            "story_id",
            sa.Integer(),
            sa.ForeignKey("stories.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_reports_story_id", "reports", ["story_id"])
    op.add_column("users", sa.Column("music_links", sa.JSON(), nullable=True))
    op.add_column("users", sa.Column("profile_song", sa.String(500), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "profile_song")
    op.drop_column("users", "music_links")
    op.drop_index("ix_reports_story_id", table_name="reports")
    op.drop_column("reports", "story_id")
    op.drop_index("ix_story_views_story_id", table_name="story_views")
    op.drop_table("story_views")
    op.drop_index("ix_stories_expires_at", table_name="stories")
    op.drop_index("ix_stories_user_id", table_name="stories")
    op.drop_table("stories")
