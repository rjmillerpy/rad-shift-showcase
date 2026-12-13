"""Add blocks, notifications, birthdates and end-to-end encrypted DMs (slice 0).

Revision ID: f7a8b9c0d1e2
Revises: e6f7a8b9c0d1
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f7a8b9c0d1e2"
down_revision: str | None = "e6f7a8b9c0d1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

USERS = "users.id"


def upgrade() -> None:
    op.add_column("users", sa.Column("birthdate", sa.Date(), nullable=True))
    op.add_column("users", sa.Column("notifications_off", sa.JSON(), nullable=True))

    op.create_table(
        "user_blocks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "blocker_id", sa.Integer(), sa.ForeignKey(USERS, ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "blocked_id", sa.Integer(), sa.ForeignKey(USERS, ondelete="CASCADE"), nullable=False
        ),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.UniqueConstraint("blocker_id", "blocked_id", name="uq_user_block"),
    )
    op.create_index("ix_user_blocks_blocker_id", "user_blocks", ["blocker_id"])
    op.create_index("ix_user_blocks_blocked_id", "user_blocks", ["blocked_id"])

    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey(USERS, ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "actor_id", sa.Integer(), sa.ForeignKey(USERS, ondelete="CASCADE"), nullable=False
        ),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column(
            "post_id", sa.Integer(), sa.ForeignKey("posts.id", ondelete="CASCADE"), nullable=True
        ),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.Column("read_at", sa.Integer(), nullable=True),
    )
    op.create_index("ix_notifications_user_created", "notifications", ["user_id", "created_at"])

    op.create_table(
        "dm_devices",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey(USERS, ondelete="CASCADE"), nullable=False
        ),
        sa.Column("device_key", sa.String(64), nullable=False),
        sa.Column("public_key", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.Column("revoked_at", sa.Integer(), nullable=True),
        sa.UniqueConstraint("user_id", "device_key", name="uq_dm_device"),
    )
    op.create_index("ix_dm_devices_user_id", "dm_devices", ["user_id"])

    op.create_table(
        "dm_key_backups",
        sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey(USERS, ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("blob", sa.LargeBinary(), nullable=False),
        sa.Column("salt", sa.LargeBinary(), nullable=False),
        sa.Column("iv", sa.LargeBinary(), nullable=False),
        sa.Column("iterations", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.Integer(), nullable=False),
    )

    op.create_table(
        "dm_conversations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_a_id", sa.Integer(), sa.ForeignKey(USERS, ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "user_b_id", sa.Integer(), sa.ForeignKey(USERS, ondelete="CASCADE"), nullable=False
        ),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column(
            "requested_by", sa.Integer(), sa.ForeignKey(USERS, ondelete="CASCADE"), nullable=True
        ),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.Column("last_message_at", sa.Integer(), nullable=True),
        sa.Column("a_read_id", sa.Integer(), nullable=True),
        sa.Column("b_read_id", sa.Integer(), nullable=True),
        sa.Column("a_hidden", sa.Integer(), nullable=True),
        sa.Column("b_hidden", sa.Integer(), nullable=True),
        sa.UniqueConstraint("user_a_id", "user_b_id", name="uq_dm_pair"),
    )
    op.create_index("ix_dm_conversations_user_a_id", "dm_conversations", ["user_a_id"])
    op.create_index("ix_dm_conversations_user_b_id", "dm_conversations", ["user_b_id"])

    op.create_table(
        "dm_messages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "conversation_id",
            sa.Integer(),
            sa.ForeignKey("dm_conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "sender_id", sa.Integer(), sa.ForeignKey(USERS, ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "sender_device_id",
            sa.Integer(),
            sa.ForeignKey("dm_devices.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("ciphertext", sa.LargeBinary(), nullable=False),
        sa.Column("iv", sa.LargeBinary(), nullable=False),
        sa.Column("commitment", sa.LargeBinary(), nullable=False),
        sa.Column("keys", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.Integer(), nullable=False),
    )
    op.create_index("ix_dm_messages_conversation_id_id", "dm_messages", ["conversation_id", "id"])

    op.add_column(
        "reports",
        sa.Column(
            "dm_message_id",
            sa.Integer(),
            sa.ForeignKey("dm_messages.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column("reports", sa.Column("evidence", sa.Text(), nullable=True))
    op.create_index("ix_reports_dm_message_id", "reports", ["dm_message_id"])


def downgrade() -> None:
    op.drop_index("ix_reports_dm_message_id", table_name="reports")
    op.drop_column("reports", "evidence")
    op.drop_column("reports", "dm_message_id")
    op.drop_table("dm_messages")
    op.drop_table("dm_conversations")
    op.drop_table("dm_key_backups")
    op.drop_table("dm_devices")
    op.drop_table("notifications")
    op.drop_table("user_blocks")
    op.drop_column("users", "notifications_off")
    op.drop_column("users", "birthdate")
