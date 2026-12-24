"""Group chat polls and events (slice 2, stage A2). New tables only.

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
"""

import sqlalchemy as sa

from alembic import op

revision = "e5f6a7b8c9d0"
down_revision = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None

USERS = "users.id"
CHATS = "group_chats.id"
MESSAGES = "group_messages.id"


def upgrade() -> None:
    op.create_table(
        "group_polls",
        sa.Column(
            "message_id",
            sa.Integer(),
            sa.ForeignKey(MESSAGES, ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "chat_id", sa.Integer(), sa.ForeignKey(CHATS, ondelete="CASCADE"), nullable=False
        ),
        sa.Column("options", sa.JSON(), nullable=False),
        sa.Column("closes_at", sa.Integer(), nullable=False),
        sa.Column("cancelled_at", sa.Integer()),
    )
    op.create_index("ix_group_polls_chat_id", "group_polls", ["chat_id"])
    op.create_table(
        "group_poll_ballots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "poll_id",
            sa.Integer(),
            sa.ForeignKey("group_polls.message_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey(USERS, ondelete="CASCADE"), nullable=False
        ),
        sa.Column("choice", sa.Integer(), nullable=False),
        sa.UniqueConstraint("poll_id", "user_id", name="uq_group_poll_ballot"),
    )
    op.create_index("ix_group_poll_ballots_user_id", "group_poll_ballots", ["user_id"])
    op.create_table(
        "group_events",
        sa.Column(
            "message_id",
            sa.Integer(),
            sa.ForeignKey(MESSAGES, ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "chat_id", sa.Integer(), sa.ForeignKey(CHATS, ondelete="CASCADE"), nullable=False
        ),
        sa.Column("title", sa.String(80), nullable=False),
        sa.Column("starts_at", sa.Integer(), nullable=False),
        sa.Column("ends_at", sa.Integer(), nullable=False),
        sa.Column("time_zone", sa.String(64), nullable=False),
        sa.Column("location", sa.String(120)),
        sa.Column("changed_at", sa.Integer()),
        sa.Column("change_note", sa.String(200)),
        sa.Column("cancelled_at", sa.Integer()),
    )
    op.create_index("ix_group_events_chat_id", "group_events", ["chat_id"])
    op.create_table(
        "group_rsvps",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "event_id",
            sa.Integer(),
            sa.ForeignKey("group_events.message_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey(USERS, ondelete="CASCADE"), nullable=False
        ),
        sa.Column("answer", sa.String(8), nullable=False),
        sa.Column("reconfirm", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("event_id", "user_id", name="uq_group_rsvp"),
    )
    op.create_index("ix_group_rsvps_user_id", "group_rsvps", ["user_id"])


def downgrade() -> None:
    op.drop_table("group_rsvps")
    op.drop_table("group_events")
    op.drop_table("group_poll_ballots")
    op.drop_table("group_polls")
