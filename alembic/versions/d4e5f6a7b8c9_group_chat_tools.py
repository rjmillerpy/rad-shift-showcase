"""Group chat tools (slice 2): channels, threads, slow mode, pins.

New tables, plus two nullable columns on group_messages (instant in Postgres:
no rewrite, existing messages stay in main chat).

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
"""

import sqlalchemy as sa

from alembic import op

revision = "d4e5f6a7b8c9"
down_revision = "c3d4e5f6a7b8"
branch_labels = None
depends_on = None

USERS = "users.id"
CHATS = "group_chats.id"
MESSAGES = "group_messages.id"


def upgrade() -> None:
    op.create_table(
        "group_tools",
        sa.Column(
            "chat_id", sa.Integer(), sa.ForeignKey(CHATS, ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("channels", sa.Boolean(), nullable=False),
        sa.Column("threads", sa.Boolean(), nullable=False),
        sa.Column("polls_events", sa.Boolean(), nullable=False),
        sa.Column("pins", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "group_channels",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "chat_id", sa.Integer(), sa.ForeignKey(CHATS, ondelete="CASCADE"), nullable=False
        ),
        sa.Column("name", sa.String(40), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey(USERS, ondelete="SET NULL")),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.Column("archived_at", sa.Integer()),
    )
    op.create_index("ix_group_channels_chat_id", "group_channels", ["chat_id"])
    op.create_table(
        "group_slow_modes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "chat_id", sa.Integer(), sa.ForeignKey(CHATS, ondelete="CASCADE"), nullable=False
        ),
        sa.Column("channel_key", sa.Integer(), nullable=False),
        sa.Column("seconds", sa.Integer(), nullable=False),
        sa.Column("until", sa.Integer()),
        sa.Column("rule", sa.String(260), nullable=False),
        sa.Column("set_by", sa.Integer(), sa.ForeignKey(USERS, ondelete="SET NULL")),
        sa.UniqueConstraint("chat_id", "channel_key", name="uq_group_slow_mode"),
    )
    op.add_column(
        "group_messages",
        sa.Column(
            "channel_id", sa.Integer(), sa.ForeignKey("group_channels.id", ondelete="SET NULL")
        ),
    )
    op.add_column(
        "group_messages",
        sa.Column("thread_of", sa.Integer(), sa.ForeignKey(MESSAGES, ondelete="SET NULL")),
    )
    op.create_index("ix_group_messages_thread_of", "group_messages", ["thread_of"])
    op.create_index(
        "ix_group_messages_chat_channel_id", "group_messages", ["chat_id", "channel_id", "id"]
    )
    op.create_table(
        "group_pins",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "chat_id", sa.Integer(), sa.ForeignKey(CHATS, ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "message_id", sa.Integer(), sa.ForeignKey(MESSAGES, ondelete="CASCADE"), nullable=False
        ),
        sa.Column("pinned_by", sa.Integer(), sa.ForeignKey(USERS, ondelete="SET NULL")),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.UniqueConstraint("message_id"),
    )
    op.create_index("ix_group_pins_chat_id", "group_pins", ["chat_id"])
    op.create_table(
        "group_threads",
        sa.Column(
            "root_id", sa.Integer(), sa.ForeignKey(MESSAGES, ondelete="CASCADE"), primary_key=True
        ),
        sa.Column(
            "chat_id", sa.Integer(), sa.ForeignKey(CHATS, ondelete="CASCADE"), nullable=False
        ),
        sa.Column("replies", sa.Integer(), nullable=False),
        sa.Column("last_reply_at", sa.Integer()),
        sa.Column("closed_at", sa.Integer()),
        sa.Column("closed_by", sa.Integer(), sa.ForeignKey(USERS, ondelete="SET NULL")),
        sa.Column("closed_rule", sa.String(260)),
    )
    op.create_index("ix_group_threads_chat_id", "group_threads", ["chat_id"])


def downgrade() -> None:
    op.drop_table("group_threads")
    op.drop_table("group_pins")
    op.drop_index("ix_group_messages_chat_channel_id", table_name="group_messages")
    op.drop_index("ix_group_messages_thread_of", table_name="group_messages")
    op.drop_column("group_messages", "thread_of")
    op.drop_column("group_messages", "channel_id")
    op.drop_table("group_slow_modes")
    op.drop_index("ix_group_channels_chat_id", table_name="group_channels")
    op.drop_table("group_channels")
    op.drop_table("group_tools")
