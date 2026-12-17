"""Add group chats, suspensions, two-moderator bans and appeals (slice 1).

Revision ID: a8b9c0d1e2f3
Revises: f7a8b9c0d1e2
Create Date: 2026-12-17

"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "a8b9c0d1e2f3"
down_revision: str | None = "f7a8b9c0d1e2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ban_proposals",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("rule", sa.String(length=20), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("proposed_by", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("decided_by", sa.Integer(), nullable=True),
        sa.Column("decided_at", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(
            ["decided_by"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(
            ["proposed_by"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_ban_proposals_status"), "ban_proposals", ["status"], unique=False)
    op.create_index(op.f("ix_ban_proposals_user_id"), "ban_proposals", ["user_id"], unique=False)
    op.create_table(
        "group_chats",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.Column("rules_version", sa.Integer(), nullable=False),
        sa.Column("last_message_at", sa.Integer(), nullable=True),
        sa.Column("ended_at", sa.Integer(), nullable=True),
        sa.Column("ended_by", sa.String(length=12), nullable=True),
        sa.Column("revived_after", sa.Integer(), nullable=True),
        sa.Column("forked_from", sa.Integer(), nullable=True),
        sa.Column("fork_point", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["forked_from"], ["group_chats.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_group_chats_ended_at"), "group_chats", ["ended_at"], unique=False)
    op.create_index(
        op.f("ix_group_chats_forked_from"), "group_chats", ["forked_from"], unique=False
    )
    op.create_table(
        "group_actions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("chat_id", sa.Integer(), nullable=False),
        sa.Column("actor_id", sa.Integer(), nullable=True),
        sa.Column("action", sa.String(length=30), nullable=False),
        sa.Column("target_user_id", sa.Integer(), nullable=True),
        sa.Column("message_id", sa.Integer(), nullable=True),
        sa.Column("rule", sa.String(length=260), nullable=True),
        sa.Column("detail", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["chat_id"], ["group_chats.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["target_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_group_actions_chat_id_id", "group_actions", ["chat_id", "id"], unique=False)
    op.create_table(
        "group_bans",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("chat_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("banned_by", sa.Integer(), nullable=True),
        sa.Column("rule", sa.String(length=260), nullable=False),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.Integer(), nullable=True),
        sa.Column("permanent_asked", sa.Boolean(), nullable=False),
        sa.Column("confirmed_by", sa.Integer(), nullable=True),
        sa.Column("lifted_at", sa.Integer(), nullable=True),
        sa.Column("lifted_how", sa.String(length=10), nullable=True),
        sa.Column("by_site", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["banned_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["chat_id"], ["group_chats.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["confirmed_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_group_bans_chat_id"), "group_bans", ["chat_id"], unique=False)
    op.create_index(op.f("ix_group_bans_user_id"), "group_bans", ["user_id"], unique=False)
    op.create_table(
        "group_invitations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("chat_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("invited_by", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["chat_id"], ["group_chats.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["invited_by"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("chat_id", "user_id", name="uq_group_invitation"),
    )
    op.create_index(
        op.f("ix_group_invitations_invited_by"), "group_invitations", ["invited_by"], unique=False
    )
    op.create_index(
        op.f("ix_group_invitations_user_id"), "group_invitations", ["user_id"], unique=False
    )
    op.create_table(
        "group_links",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("chat_id", sa.Integer(), nullable=False),
        sa.Column("token", sa.String(length=64), nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.Integer(), nullable=False),
        sa.Column("max_uses", sa.Integer(), nullable=False),
        sa.Column("uses", sa.Integer(), nullable=False),
        sa.Column("revoked_at", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["chat_id"], ["group_chats.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token"),
    )
    op.create_index(op.f("ix_group_links_chat_id"), "group_links", ["chat_id"], unique=False)
    op.create_table(
        "group_members",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("chat_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(length=10), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("joined_at", sa.Integer(), nullable=False),
        sa.Column("history", sa.JSON(), nullable=False),
        sa.Column("shares_history", sa.Boolean(), nullable=True),
        sa.Column("last_read_id", sa.Integer(), nullable=False),
        sa.Column("show_receipts", sa.Boolean(), nullable=False),
        sa.Column("notify", sa.String(length=10), nullable=False),
        sa.Column("muted_until", sa.Integer(), nullable=True),
        sa.Column("mute_rule", sa.String(length=260), nullable=True),
        sa.Column("no_admin_until", sa.Integer(), nullable=True),
        sa.Column("bans_paused", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["chat_id"], ["group_chats.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("chat_id", "user_id", name="uq_group_member"),
    )
    op.create_index(op.f("ix_group_members_user_id"), "group_members", ["user_id"], unique=False)
    op.create_table(
        "group_rules",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("chat_id", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("rules", sa.JSON(), nullable=False),
        sa.Column("after_message", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["chat_id"], ["group_chats.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("chat_id", "version", name="uq_group_rules_version"),
    )
    op.create_table(
        "moderation_appeals",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("action_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.Column("decided_by", sa.Integer(), nullable=True),
        sa.Column("decided_at", sa.Integer(), nullable=True),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("same_moderator", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["action_id"], ["admin_actions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["decided_by"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("action_id"),
    )
    op.create_index(
        op.f("ix_moderation_appeals_status"), "moderation_appeals", ["status"], unique=False
    )
    op.create_index(
        op.f("ix_moderation_appeals_user_id"), "moderation_appeals", ["user_id"], unique=False
    )
    op.create_table(
        "group_messages",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("chat_id", sa.Integer(), nullable=False),
        sa.Column("sender_id", sa.Integer(), nullable=True),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("text", sa.Text(), nullable=True),
        sa.Column("image_url", sa.String(length=500), nullable=True),
        sa.Column("post_id", sa.Integer(), nullable=True),
        sa.Column("reply_to", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.Column("deleted_at", sa.Integer(), nullable=True),
        sa.Column("removed_at", sa.Integer(), nullable=True),
        sa.Column("removed_rule", sa.String(length=260), nullable=True),
        sa.Column("removed_by_site", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["chat_id"], ["group_chats.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["post_id"], ["posts.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["reply_to"], ["group_messages.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["sender_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_group_messages_chat_id_id", "group_messages", ["chat_id", "id"], unique=False
    )
    op.create_index(
        op.f("ix_group_messages_deleted_at"), "group_messages", ["deleted_at"], unique=False
    )
    op.create_index(op.f("ix_group_messages_post_id"), "group_messages", ["post_id"], unique=False)
    op.create_index(
        op.f("ix_group_messages_removed_at"), "group_messages", ["removed_at"], unique=False
    )
    op.create_index(
        op.f("ix_group_messages_reply_to"), "group_messages", ["reply_to"], unique=False
    )
    op.create_table(
        "group_votes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("chat_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("target_user_id", sa.Integer(), nullable=False),
        sa.Column("ban_id", sa.Integer(), nullable=True),
        sa.Column("opened_by", sa.Integer(), nullable=False),
        sa.Column("opened_at", sa.Integer(), nullable=False),
        sa.Column("closes_at", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("yes", sa.Integer(), nullable=True),
        sa.Column("no", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["ban_id"], ["group_bans.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["chat_id"], ["group_chats.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["opened_by"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["target_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_group_votes_chat_id"), "group_votes", ["chat_id"], unique=False)
    op.create_index(op.f("ix_group_votes_status"), "group_votes", ["status"], unique=False)
    op.create_table(
        "group_ballots",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("vote_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("yes", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["vote_id"], ["group_votes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("vote_id", "user_id", name="uq_group_ballot"),
    )
    op.create_table(
        "group_reactions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("message_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("emoji", sa.String(length=32), nullable=False),
        sa.ForeignKeyConstraint(["message_id"], ["group_messages.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("message_id", "user_id", "emoji", name="uq_group_reaction"),
    )
    op.add_column("admin_actions", sa.Column("affected_user_id", sa.Integer(), nullable=True))
    op.add_column("admin_actions", sa.Column("rule", sa.String(length=20), nullable=True))
    op.create_index(
        op.f("ix_admin_actions_affected_user_id"),
        "admin_actions",
        ["affected_user_id"],
        unique=False,
    )
    op.create_foreign_key(None, "admin_actions", "users", ["affected_user_id"], ["id"])
    op.add_column("notifications", sa.Column("group_chat_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        None, "notifications", "group_chats", ["group_chat_id"], ["id"], ondelete="CASCADE"
    )
    op.add_column("posts", sa.Column("removed_at", sa.Integer(), nullable=True))
    op.add_column("reports", sa.Column("group_chat_id", sa.Integer(), nullable=True))
    op.add_column("reports", sa.Column("group_message_id", sa.Integer(), nullable=True))
    op.alter_column("reports", "reporter_user_id", existing_type=sa.INTEGER(), nullable=True)
    op.create_index(op.f("ix_reports_group_chat_id"), "reports", ["group_chat_id"], unique=False)
    op.create_index(
        op.f("ix_reports_group_message_id"), "reports", ["group_message_id"], unique=False
    )
    op.create_foreign_key(
        None, "reports", "group_chats", ["group_chat_id"], ["id"], ondelete="SET NULL"
    )
    op.create_foreign_key(
        None, "reports", "group_messages", ["group_message_id"], ["id"], ondelete="SET NULL"
    )
    op.add_column("users", sa.Column("suspended_until", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "suspended_until")
    op.drop_index(op.f("ix_reports_group_message_id"), table_name="reports")
    op.drop_index(op.f("ix_reports_group_chat_id"), table_name="reports")
    # Reports the site raised itself have no reporter to go back to.
    op.execute("DELETE FROM reports WHERE reporter_user_id IS NULL")
    op.alter_column("reports", "reporter_user_id", existing_type=sa.INTEGER(), nullable=False)
    op.drop_column("reports", "group_message_id")
    op.drop_column("reports", "group_chat_id")
    op.drop_column("posts", "removed_at")
    op.drop_column("notifications", "group_chat_id")
    op.drop_index(op.f("ix_admin_actions_affected_user_id"), table_name="admin_actions")
    op.drop_column("admin_actions", "rule")
    op.drop_column("admin_actions", "affected_user_id")
    op.drop_table("group_reactions")
    op.drop_table("group_ballots")
    op.drop_index(op.f("ix_group_votes_status"), table_name="group_votes")
    op.drop_index(op.f("ix_group_votes_chat_id"), table_name="group_votes")
    op.drop_table("group_votes")
    op.drop_index(op.f("ix_group_messages_reply_to"), table_name="group_messages")
    op.drop_index(op.f("ix_group_messages_removed_at"), table_name="group_messages")
    op.drop_index(op.f("ix_group_messages_post_id"), table_name="group_messages")
    op.drop_index(op.f("ix_group_messages_deleted_at"), table_name="group_messages")
    op.drop_index("ix_group_messages_chat_id_id", table_name="group_messages")
    op.drop_table("group_messages")
    op.drop_index(op.f("ix_moderation_appeals_user_id"), table_name="moderation_appeals")
    op.drop_index(op.f("ix_moderation_appeals_status"), table_name="moderation_appeals")
    op.drop_table("moderation_appeals")
    op.drop_table("group_rules")
    op.drop_index(op.f("ix_group_members_user_id"), table_name="group_members")
    op.drop_table("group_members")
    op.drop_index(op.f("ix_group_links_chat_id"), table_name="group_links")
    op.drop_table("group_links")
    op.drop_index(op.f("ix_group_invitations_user_id"), table_name="group_invitations")
    op.drop_index(op.f("ix_group_invitations_invited_by"), table_name="group_invitations")
    op.drop_table("group_invitations")
    op.drop_index(op.f("ix_group_bans_user_id"), table_name="group_bans")
    op.drop_index(op.f("ix_group_bans_chat_id"), table_name="group_bans")
    op.drop_table("group_bans")
    op.drop_index("ix_group_actions_chat_id_id", table_name="group_actions")
    op.drop_table("group_actions")
    op.drop_index(op.f("ix_group_chats_forked_from"), table_name="group_chats")
    op.drop_index(op.f("ix_group_chats_ended_at"), table_name="group_chats")
    op.drop_table("group_chats")
    op.drop_index(op.f("ix_ban_proposals_user_id"), table_name="ban_proposals")
    op.drop_index(op.f("ix_ban_proposals_status"), table_name="ban_proposals")
    op.drop_table("ban_proposals")
