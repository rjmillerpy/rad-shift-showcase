"""add two-step sign-in

Revision ID: f3a4b5c6d7e8
Revises: e2f3a4b5c6d7
"""

import sqlalchemy as sa

from alembic import op

revision = "f3a4b5c6d7e8"
down_revision = "e2f3a4b5c6d7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("two_step_secret", sa.String(length=200), nullable=True))
    op.add_column("users", sa.Column("two_step_on_at", sa.Integer(), nullable=True))
    op.add_column("users", sa.Column("two_step_last_step", sa.Integer(), nullable=True))
    op.create_table(
        "two_step_backup_codes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("used_at", sa.Integer(), nullable=True),
    )
    op.create_index(
        "ix_two_step_backup_codes_user_id", "two_step_backup_codes", ["user_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_two_step_backup_codes_user_id", table_name="two_step_backup_codes")
    op.drop_table("two_step_backup_codes")
    op.drop_column("users", "two_step_last_step")
    op.drop_column("users", "two_step_on_at")
    op.drop_column("users", "two_step_secret")
