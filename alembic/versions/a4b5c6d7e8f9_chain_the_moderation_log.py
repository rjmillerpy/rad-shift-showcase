"""chain the moderation log

Revision ID: a4b5c6d7e8f9
Revises: f3a4b5c6d7e8

Adds prev_hash and entry_hash to admin_actions (app/admin/chain.py) and
fills them for the rows already there, in id order. The previous image
doesn't know the columns, so they're nullable here and the app fills them.
"""

import hashlib
import json

import sqlalchemy as sa

from alembic import op

revision = "a4b5c6d7e8f9"
down_revision = "f3a4b5c6d7e8"
branch_labels = None
depends_on = None

GENESIS = "0" * 64
# A copy of app/admin/chain.py's FIELDS and entry_hash, frozen: a migration
# must not change if the app's code does.
FIELDS = (
    "admin_user_id",
    "action_type",
    "target_type",
    "target_id",
    "reason",
    "affected_user_id",
    "rule",
    "action_metadata",
    "unix_timestamp",
)


def _hash(prev: str, row: dict) -> str:
    body = json.dumps(
        {name: row.get(name) for name in FIELDS},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=str,
    )
    return hashlib.sha256((prev + body).encode("utf-8")).hexdigest()


def upgrade() -> None:
    op.add_column("admin_actions", sa.Column("prev_hash", sa.String(length=64), nullable=True))
    op.add_column("admin_actions", sa.Column("entry_hash", sa.String(length=64), nullable=True))
    bind = op.get_bind()
    table = sa.table(
        "admin_actions",
        sa.column("id", sa.Integer),
        sa.column("prev_hash", sa.String),
        sa.column("entry_hash", sa.String),
        *(sa.column(name, sa.JSON if name == "action_metadata" else sa.String) for name in FIELDS),
    )
    rows = bind.execute(sa.select(table).order_by(table.c.id)).mappings().all()
    prev = GENESIS
    for row in rows:
        values = dict(row)
        for name in ("admin_user_id", "target_id", "affected_user_id", "unix_timestamp"):
            if values[name] is not None:
                values[name] = int(values[name])
        digest = _hash(prev, values)
        bind.execute(
            table.update().where(table.c.id == row["id"]).values(prev_hash=prev, entry_hash=digest)
        )
        prev = digest
    op.create_unique_constraint("uq_admin_actions_entry_hash", "admin_actions", ["entry_hash"])


def downgrade() -> None:
    op.drop_constraint("uq_admin_actions_entry_hash", "admin_actions", type_="unique")
    op.drop_column("admin_actions", "entry_hash")
    op.drop_column("admin_actions", "prev_hash")
