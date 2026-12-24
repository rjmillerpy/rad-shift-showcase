"""Announcement chats (slice 2, stage B): a kind on the chat, named posters,
and who opened a thread. One new table and two nullable columns.

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
"""

import sqlalchemy as sa

from alembic import op

revision = "f6a7b8c9d0e1"
down_revision = "e5f6a7b8c9d0"
branch_labels = None
depends_on = None

USERS = "users.id"
CHATS = "group_chats.id"


def upgrade() -> None:
    op.add_column("group_chats", sa.Column("kind", sa.String(10)))
    op.add_column(
        "group_threads",
        sa.Column("opened_by", sa.Integer(), sa.ForeignKey(USERS, ondelete="SET NULL")),
    )
    op.create_table(
        "group_posters",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "chat_id", sa.Integer(), sa.ForeignKey(CHATS, ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey(USERS, ondelete="CASCADE"), nullable=False
        ),
        sa.Column("granted_by", sa.Integer(), sa.ForeignKey(USERS, ondelete="SET NULL")),
        sa.Column("granted_at", sa.Integer(), nullable=False),
        sa.UniqueConstraint("chat_id", "user_id", name="uq_group_poster"),
    )
    op.create_index("ix_group_posters_chat_id", "group_posters", ["chat_id"])
    op.create_index("ix_group_posters_user_id", "group_posters", ["user_id"])


def downgrade() -> None:
    op.drop_table("group_posters")
    op.drop_column("group_threads", "opened_by")
    op.drop_column("group_chats", "kind")
