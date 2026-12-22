"""reading settings, reactions that say something, and save for later

Revision ID: e8f9a0b1c2d3
Revises: d7e8f9a0b1c2

Thinking-first design, Phase 1. users.reading_settings holds where feeds stop
and whether the reading view is on. post_reactions holds one reaction per
person per post ("helpful", "fair point" ...) with an optional note.
post_saves gains "save for later": later, return_after and returned_at.
Additive: the previous image keeps working against the migrated database.
"""

import sqlalchemy as sa
from alembic import op

revision = "e8f9a0b1c2d3"
down_revision = "d7e8f9a0b1c2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("reading_settings", sa.JSON(), nullable=True))
    op.create_table(
        "post_reactions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("post_id", sa.Integer(), sa.ForeignKey("posts.id"), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("note", sa.String(140), nullable=True),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.UniqueConstraint("user_id", "post_id", name="unique_user_post_reaction"),
    )
    op.create_index("ix_post_reactions_user_id", "post_reactions", ["user_id"])
    op.create_index("ix_post_reactions_post_id", "post_reactions", ["post_id"])
    op.add_column(
        "post_saves",
        sa.Column("later", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("post_saves", sa.Column("return_after", sa.Integer(), nullable=True))
    op.add_column("post_saves", sa.Column("returned_at", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("post_saves", "returned_at")
    op.drop_column("post_saves", "return_after")
    op.drop_column("post_saves", "later")
    op.drop_index("ix_post_reactions_post_id", table_name="post_reactions")
    op.drop_index("ix_post_reactions_user_id", table_name="post_reactions")
    op.drop_table("post_reactions")
    op.drop_column("users", "reading_settings")
