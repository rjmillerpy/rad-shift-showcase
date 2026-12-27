"""Group chats slice 3A: widgets (list, tally, note), one letter over, and the
switches for them. Two new tables and three columns with a false default.

Revision ID: a7b8c9d0e1f2
Revises: f6a7b8c9d0e1
"""

import sqlalchemy as sa

from alembic import op

revision = "a7b8c9d0e1f2"
down_revision = "f6a7b8c9d0e1"
branch_labels = None
depends_on = None

USERS = "users.id"
CHATS = "group_chats.id"
NEW_SWITCHES = ("widgets", "games", "widgets_open")


def upgrade() -> None:
    for name in NEW_SWITCHES:
        op.add_column(
            "group_tools",
            sa.Column(name, sa.Boolean(), nullable=False, server_default=sa.false()),
        )
    op.create_table(
        "group_widgets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "chat_id", sa.Integer(), sa.ForeignKey(CHATS, ondelete="CASCADE"), nullable=False
        ),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("next_id", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey(USERS, ondelete="SET NULL")),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.Column("updated_by", sa.Integer(), sa.ForeignKey(USERS, ondelete="SET NULL")),
        sa.Column("updated_at", sa.Integer(), nullable=False),
        sa.Column("archived_at", sa.Integer()),
        sa.Column("archived_by", sa.Integer(), sa.ForeignKey(USERS, ondelete="SET NULL")),
    )
    op.create_index("ix_group_widgets_chat_id", "group_widgets", ["chat_id"])
    op.create_table(
        "group_games",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "chat_id", sa.Integer(), sa.ForeignKey(CHATS, ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "message_id",
            sa.Integer(),
            sa.ForeignKey("group_messages.id", ondelete="CASCADE"),
            unique=True,
        ),
        sa.Column(
            "started_by", sa.Integer(), sa.ForeignKey(USERS, ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "partner", sa.Integer(), sa.ForeignKey(USERS, ondelete="CASCADE"), nullable=False
        ),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("opening", sa.String(8), nullable=False),
        sa.Column("moves", sa.JSON(), nullable=False),
        sa.Column("turn", sa.Integer()),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.Column("ended_by", sa.Integer(), sa.ForeignKey(USERS, ondelete="SET NULL")),
        sa.Column("ended_at", sa.Integer()),
    )
    op.create_index("ix_group_games_chat_id", "group_games", ["chat_id"])
    op.create_index("ix_group_games_partner", "group_games", ["partner"])


def downgrade() -> None:
    op.drop_table("group_games")
    op.drop_table("group_widgets")
    for name in reversed(NEW_SWITCHES):
        op.drop_column("group_tools", name)
