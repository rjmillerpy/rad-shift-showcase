"""group learning: this month (months, bits, joins, suggestions, votes) and boards

Revision ID: b2c3d4e5f6a7
Revises: a1c2e3f4a5b6

Thinking-first design, Phase 4 slice 1 (app/learning/group_models.py). New
tables only: the previous image keeps working against the migrated database.
"""

import sqlalchemy as sa
from alembic import op

revision = "b2c3d4e5f6a7"
down_revision = "a1c2e3f4a5b6"
branch_labels = None
depends_on = None

USERS = "users.id"
CHATS = "group_chats.id"


def _id() -> sa.Column:
    return sa.Column("id", sa.Integer(), primary_key=True)


def _fk(name: str, target: str, ondelete: str = "CASCADE", nullable: bool = False) -> sa.Column:
    return sa.Column(
        name, sa.Integer(), sa.ForeignKey(target, ondelete=ondelete), nullable=nullable
    )


def _at(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.Integer(), nullable=nullable)


def _text(name: str, length: int, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.String(length), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "group_months",
        _id(),
        _fk("chat_id", CHATS),
        sa.Column("month", sa.String(7), nullable=False),
        _text("title", 80, nullable=False),
        _text("blurb", 200),
        _fk("created_by", USERS, "SET NULL", nullable=True),
        _at("created_at"),
        sa.UniqueConstraint("chat_id", "month", name="unique_group_month"),
    )
    op.create_table(
        "group_month_bits",
        _id(),
        _fk("month_id", "group_months.id"),
        _text("prompt", 200, nullable=False),
        _text("link_url", 500),
        _text("link_label", 80),
        _fk("created_by", USERS),
        _at("created_at"),
        _at("week_of"),
    )
    op.create_index("ix_group_month_bits_month_id", "group_month_bits", ["month_id"])
    op.create_table(
        "group_month_joins",
        _id(),
        _fk("month_id", "group_months.id"),
        _fk("user_id", USERS),
        sa.UniqueConstraint("month_id", "user_id", name="unique_month_join"),
    )
    op.create_index("ix_group_month_joins_user_id", "group_month_joins", ["user_id"])
    op.create_table(
        "group_month_suggestions",
        _id(),
        _fk("chat_id", CHATS),
        _text("title", 80, nullable=False),
        _text("blurb", 200),
        _fk("suggested_by", USERS),
        _at("created_at"),
        _at("used_at", nullable=True),
    )
    op.create_index(
        "ix_group_month_suggestions_chat_id", "group_month_suggestions", ["chat_id"]
    )
    op.create_table(
        "group_month_votes",
        _id(),
        _fk("suggestion_id", "group_month_suggestions.id"),
        _fk("user_id", USERS),
        sa.UniqueConstraint("suggestion_id", "user_id", name="unique_suggestion_vote"),
    )
    op.create_index("ix_group_month_votes_user_id", "group_month_votes", ["user_id"])
    op.create_table(
        "group_boards",
        _id(),
        _fk("chat_id", CHATS),
        _text("question", 120, nullable=False),
        _fk("created_by", USERS, "SET NULL", nullable=True),
        _at("created_at"),
        _at("updated_at"),
    )
    op.create_index("ix_group_boards_chat_id", "group_boards", ["chat_id"])
    op.create_table(
        "group_board_pins",
        _id(),
        _fk("board_id", "group_boards.id"),
        sa.Column("kind", sa.String(8), nullable=False),
        _text("title", 120, nullable=False),
        _text("quote", 300),
        _text("link_url", 500),
        _text("link_label", 80),
        _text("note", 200),
        sa.Column("x", sa.Float(), nullable=True),
        sa.Column("y", sa.Float(), nullable=True),
        _fk("pinned_by", USERS),
        _at("created_at"),
        _at("edited_at", nullable=True),
        _at("removed_at", nullable=True),
    )
    op.create_index("ix_group_board_pins_board_id", "group_board_pins", ["board_id"])
    op.create_table(
        "group_board_pin_edits",
        _id(),
        _fk("pin_id", "group_board_pins.id"),
        _fk("edited_by", USERS),
        _at("at"),
        sa.Column("before", sa.JSON(), nullable=False),
    )
    op.create_index("ix_group_board_pin_edits_pin_id", "group_board_pin_edits", ["pin_id"])
    op.create_table(
        "group_board_strings",
        _id(),
        _fk("board_id", "group_boards.id"),
        _fk("source_id", "group_board_pins.id"),
        _fk("claim_id", "group_board_pins.id"),
        sa.Column("stance", sa.String(8), nullable=False),
        _text("note", 120),
        _fk("added_by", USERS),
        _at("created_at"),
        sa.UniqueConstraint("source_id", "claim_id", name="unique_board_string"),
    )
    op.create_index("ix_group_board_strings_board", "group_board_strings", ["board_id"])


def downgrade() -> None:
    for table in (
        "group_board_strings",
        "group_board_pin_edits",
        "group_board_pins",
        "group_boards",
        "group_month_votes",
        "group_month_suggestions",
        "group_month_joins",
        "group_month_bits",
        "group_months",
    ):
        op.drop_table(table)
