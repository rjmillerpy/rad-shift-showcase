"""add coordination checks and automated-account labels

Revision ID: b5c6d7e8f9a0
Revises: a4b5c6d7e8f9

Times on likes, saves and laughs (older ones stay empty), a label for
accounts run by a program (set for every generator account already there),
and the clusters moderators review (app/integrity). All additive: the
previous image keeps working.
"""

import sqlalchemy as sa

from alembic import op

revision = "b5c6d7e8f9a0"
down_revision = "a4b5c6d7e8f9"
branch_labels = None
depends_on = None

REACTIONS = ("post_like", "post_saves", "post_laughs")


def upgrade() -> None:
    for table in REACTIONS:
        op.add_column(table, sa.Column("created_at", sa.Integer(), nullable=True))
    op.add_column(
        "users",
        sa.Column("is_automated", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.execute(
        "UPDATE users SET is_automated = true"
        " WHERE id IN (SELECT user_id FROM generator_profiles)"
    )
    op.create_table(
        "coordination_clusters",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("detected_at", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("members", sa.JSON(), nullable=False),
        sa.Column("shared_posts", sa.Integer(), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=True),
        sa.Column(
            "reviewed_by",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("reviewed_at", sa.Integer(), nullable=True),
    )
    op.create_index(
        "ix_coordination_clusters_detected_at", "coordination_clusters", ["detected_at"]
    )
    op.create_index("ix_coordination_clusters_status", "coordination_clusters", ["status"])


def downgrade() -> None:
    op.drop_index("ix_coordination_clusters_status", table_name="coordination_clusters")
    op.drop_index("ix_coordination_clusters_detected_at", table_name="coordination_clusters")
    op.drop_table("coordination_clusters")
    op.drop_column("users", "is_automated")
    for table in REACTIONS:
        op.drop_column(table, "created_at")
