"""a reply's intent and source

Revision ID: f0a1b2c3d4e5
Revises: e8f9a0b1c2d3

Thinking-first design, Phase 2. A reply may say what it is doing
(posts.reply_intent: asking, adding, pushing_back, joking) and where it comes
from (posts.reply_source: a link, or a passage quoted from the post it
answers). Both nullable. Additive: the previous image keeps working against
the migrated database.
"""

import sqlalchemy as sa
from alembic import op

revision = "f0a1b2c3d4e5"
down_revision = "e8f9a0b1c2d3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("posts", sa.Column("reply_intent", sa.String(20), nullable=True))
    op.add_column("posts", sa.Column("reply_source", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("posts", "reply_source")
    op.drop_column("posts", "reply_intent")
