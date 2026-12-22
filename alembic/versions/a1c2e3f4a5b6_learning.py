"""learning: recall cards, answers, calls, settings, reading clubs

Revision ID: a1c2e3f4a5b6
Revises: f0a1b2c3d4e5

Thinking-first design, Phase 3 (app/learning/). New tables recall_cards,
recall_answers, learning_calls and learning_settings, and a nullable
group_chats.club_post_id marking a group chat as a reading club. Additive:
the previous image keeps working against the migrated database.
"""

import sqlalchemy as sa
from alembic import op

revision = "a1c2e3f4a5b6"
down_revision = "f0a1b2c3d4e5"
branch_labels = None
depends_on = None

USERS = "users.id"
POSTS = "posts.id"


def _user_id() -> sa.Column:
    return sa.Column(
        "user_id", sa.Integer(), sa.ForeignKey(USERS, ondelete="CASCADE"), nullable=False
    )


def upgrade() -> None:
    op.create_table(
        "recall_cards",
        sa.Column("id", sa.Integer(), primary_key=True),
        _user_id(),
        sa.Column(
            "post_id", sa.Integer(), sa.ForeignKey(POSTS, ondelete="CASCADE"), nullable=False
        ),
        sa.Column("question", sa.String(200), nullable=True),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.Column("due_at", sa.Integer(), nullable=False),
        sa.Column("interval_days", sa.Float(), nullable=False),
        sa.Column("ease", sa.Float(), nullable=False),
        sa.Column("got_it_count", sa.Integer(), nullable=False),
        sa.Column("shown_at", sa.Integer(), nullable=True),
        sa.Column("answered_at", sa.Integer(), nullable=True),
        sa.UniqueConstraint("user_id", "post_id", name="unique_user_post_recall"),
    )
    op.create_index("ix_recall_cards_post_id", "recall_cards", ["post_id"])
    op.create_index("ix_recall_cards_user_due", "recall_cards", ["user_id", "due_at"])
    op.create_table(
        "recall_answers",
        sa.Column("id", sa.Integer(), primary_key=True),
        _user_id(),
        sa.Column(
            "post_id", sa.Integer(), sa.ForeignKey(POSTS, ondelete="CASCADE"), nullable=False
        ),
        sa.Column("result", sa.String(12), nullable=False),
        sa.Column("at", sa.Integer(), nullable=False),
    )
    op.create_index("ix_recall_answers_user_at", "recall_answers", ["user_id", "at"])
    op.create_table(
        "learning_calls",
        sa.Column("id", sa.Integer(), primary_key=True),
        _user_id(),
        sa.Column(
            "post_id", sa.Integer(), sa.ForeignKey(POSTS, ondelete="SET NULL"), nullable=True
        ),
        sa.Column("text", sa.String(280), nullable=False),
        sa.Column("confidence", sa.String(12), nullable=True),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.Column("due_at", sa.Integer(), nullable=False),
        sa.Column("settled_at", sa.Integer(), nullable=True),
        sa.Column("outcome", sa.String(10), nullable=True),
        sa.Column("note", sa.String(280), nullable=True),
    )
    op.create_index("ix_learning_calls_user_due", "learning_calls", ["user_id", "due_at"])
    op.create_table(
        "learning_settings",
        sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey(USERS, ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("recall_on", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("record_activity", sa.Boolean(), nullable=False, server_default="true"),
    )
    op.add_column(
        "group_chats",
        sa.Column(
            "club_post_id",
            sa.Integer(),
            sa.ForeignKey(POSTS, ondelete="SET NULL", name="fk_group_chats_club_post_id"),
            nullable=True,
        ),
    )
    op.create_index("ix_group_chats_club_post_id", "group_chats", ["club_post_id"])


def downgrade() -> None:
    op.drop_index("ix_group_chats_club_post_id", table_name="group_chats")
    op.drop_constraint("fk_group_chats_club_post_id", "group_chats", type_="foreignkey")
    op.drop_column("group_chats", "club_post_id")
    op.drop_table("learning_settings")
    op.drop_table("learning_calls")
    op.drop_table("recall_answers")
    op.drop_table("recall_cards")
