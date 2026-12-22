"""Private group chats (not end-to-end encrypted, unlike DMs: decided 2026-12-13)."""

from sqlalchemy import JSON, Boolean, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.common.db import Base

USERS = "users.id"
CHATS = "group_chats.id"


class GroupChat(Base):
    __tablename__ = "group_chats"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    created_by: Mapped[int | None] = mapped_column(Integer, ForeignKey(USERS, ondelete="SET NULL"))
    created_at: Mapped[int] = mapped_column(Integer)
    rules_version: Mapped[int] = mapped_column(Integer, default=1)
    last_message_at: Mapped[int | None] = mapped_column(Integer)
    ended_at: Mapped[int | None] = mapped_column(Integer, index=True)
    ended_by: Mapped[str | None] = mapped_column(String(12))
    # Messages up to this one were sent before the chat was last revived.
    revived_after: Mapped[int | None] = mapped_column(Integer)
    # A fork shows the history its members were part of, up to this message.
    forked_from: Mapped[int | None] = mapped_column(
        Integer, ForeignKey(CHATS, ondelete="SET NULL"), index=True
    )
    fork_point: Mapped[int | None] = mapped_column(Integer)
    # Set when the chat is a reading club about this post (app/learning/clubs.py).
    club_post_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("posts.id", ondelete="SET NULL"), index=True
    )


class GroupRules(Base):
    """Every version of a chat's rules, so nobody is judged by one added later."""

    __tablename__ = "group_rules"
    __table_args__ = (UniqueConstraint("chat_id", "version", name="uq_group_rules_version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[int] = mapped_column(Integer, ForeignKey(CHATS, ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    # [{"id": "k3f9", "text": "..."}]: a rule keeps its id while its words stay the same.
    rules: Mapped[list] = mapped_column(JSON)
    # In force for messages after this one.
    after_message: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[int] = mapped_column(Integer)


class GroupMember(Base):
    __tablename__ = "group_members"
    __table_args__ = (UniqueConstraint("chat_id", "user_id", name="uq_group_member"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[int] = mapped_column(Integer, ForeignKey(CHATS, ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey(USERS, ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(10))
    joined_at: Mapped[int] = mapped_column(Integer)
    # What they may read: [[chat id, after message id, up to message id or null], ...]
    history: Mapped[list] = mapped_column(JSON)
    # Back after a revival: whether they agreed to bring the old messages back.
    shares_history: Mapped[bool | None] = mapped_column(Boolean)
    last_read_id: Mapped[int] = mapped_column(Integer, default=0)
    show_receipts: Mapped[bool] = mapped_column(Boolean, default=False)
    notify: Mapped[str] = mapped_column(String(10), default="all")
    muted_until: Mapped[int | None] = mapped_column(Integer)
    mute_rule: Mapped[str | None] = mapped_column(String(260))
    no_admin_until: Mapped[int | None] = mapped_column(Integer)
    bans_paused: Mapped[bool] = mapped_column(Boolean, default=False)


class GroupMessage(Base):
    __tablename__ = "group_messages"
    __table_args__ = (Index("ix_group_messages_chat_id_id", "chat_id", "id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[int] = mapped_column(Integer, ForeignKey(CHATS, ondelete="CASCADE"))
    sender_id: Mapped[int | None] = mapped_column(Integer, ForeignKey(USERS, ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(10))
    text: Mapped[str | None] = mapped_column(Text)
    image_url: Mapped[str | None] = mapped_column(String(500))
    post_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("posts.id", ondelete="SET NULL"), index=True
    )
    reply_to: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("group_messages.id", ondelete="SET NULL"), index=True
    )
    created_at: Mapped[int] = mapped_column(Integer)
    deleted_at: Mapped[int | None] = mapped_column(Integer, index=True)  # by its sender
    removed_at: Mapped[int | None] = mapped_column(Integer, index=True)  # by an admin
    removed_rule: Mapped[str | None] = mapped_column(String(260))
    # A RadShift moderator removed it: this chat\'s admins can\'t put it back.
    removed_by_site: Mapped[bool] = mapped_column(Boolean, default=False)


class GroupReaction(Base):
    __tablename__ = "group_reactions"
    __table_args__ = (UniqueConstraint("message_id", "user_id", "emoji", name="uq_group_reaction"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    message_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("group_messages.id", ondelete="CASCADE")
    )
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey(USERS, ondelete="CASCADE"))
    emoji: Mapped[str] = mapped_column(String(32))


class GroupLink(Base):
    """An invite link. Expires, runs out, and can be switched off."""

    __tablename__ = "group_links"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[int] = mapped_column(Integer, ForeignKey(CHATS, ondelete="CASCADE"), index=True)
    token: Mapped[str] = mapped_column(String(64), unique=True)
    created_by: Mapped[int] = mapped_column(Integer, ForeignKey(USERS, ondelete="CASCADE"))
    created_at: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[int] = mapped_column(Integer)
    max_uses: Mapped[int] = mapped_column(Integer)
    uses: Mapped[int] = mapped_column(Integer, default=0)
    revoked_at: Mapped[int | None] = mapped_column(Integer)


class GroupInvitation(Base):
    """One person asked in by name: to join, to come back, or to follow a fork."""

    __tablename__ = "group_invitations"
    __table_args__ = (UniqueConstraint("chat_id", "user_id", name="uq_group_invitation"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[int] = mapped_column(Integer, ForeignKey(CHATS, ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey(USERS, ondelete="CASCADE"), index=True)
    invited_by: Mapped[int] = mapped_column(
        Integer, ForeignKey(USERS, ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(10))
    created_at: Mapped[int] = mapped_column(Integer)


class GroupBan(Base):
    __tablename__ = "group_bans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[int] = mapped_column(Integer, ForeignKey(CHATS, ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey(USERS, ondelete="CASCADE"), index=True)
    banned_by: Mapped[int | None] = mapped_column(Integer, ForeignKey(USERS, ondelete="SET NULL"))
    rule: Mapped[str] = mapped_column(String(260))
    created_at: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[int | None] = mapped_column(Integer)  # null: permanent
    # One admin asked for it to be permanent; it stays 30 days until another agrees.
    permanent_asked: Mapped[bool] = mapped_column(Boolean, default=False)
    confirmed_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey(USERS, ondelete="SET NULL")
    )
    lifted_at: Mapped[int | None] = mapped_column(Integer)
    lifted_how: Mapped[str | None] = mapped_column(String(10))  # admin, vote, appeal
    # By a RadShift moderator: only an appeal to RadShift ends it early.
    by_site: Mapped[bool] = mapped_column(Boolean, default=False)


class GroupVote(Base):
    """Members overruling an admin. Who voted which way is never shown."""

    __tablename__ = "group_votes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[int] = mapped_column(Integer, ForeignKey(CHATS, ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    target_user_id: Mapped[int] = mapped_column(Integer, ForeignKey(USERS, ondelete="CASCADE"))
    ban_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("group_bans.id", ondelete="CASCADE")
    )
    opened_by: Mapped[int] = mapped_column(Integer, ForeignKey(USERS, ondelete="CASCADE"))
    opened_at: Mapped[int] = mapped_column(Integer)
    closes_at: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10), index=True)
    yes: Mapped[int | None] = mapped_column(Integer)  # the totals, once it's over
    no: Mapped[int | None] = mapped_column(Integer)


class GroupBallot(Base):
    __tablename__ = "group_ballots"
    __table_args__ = (UniqueConstraint("vote_id", "user_id", name="uq_group_ballot"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vote_id: Mapped[int] = mapped_column(Integer, ForeignKey("group_votes.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey(USERS, ondelete="CASCADE"))
    yes: Mapped[bool] = mapped_column(Boolean)


class GroupAction(Base):
    """The mod log: everything an admin or a vote did. Every member can read it."""

    __tablename__ = "group_actions"
    __table_args__ = (Index("ix_group_actions_chat_id_id", "chat_id", "id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[int] = mapped_column(Integer, ForeignKey(CHATS, ondelete="CASCADE"))
    # Null: the members' vote, or a site moderator (action says which).
    actor_id: Mapped[int | None] = mapped_column(Integer, ForeignKey(USERS, ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(30))
    target_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey(USERS, ondelete="SET NULL")
    )
    message_id: Mapped[int | None] = mapped_column(Integer)
    rule: Mapped[str | None] = mapped_column(String(260))
    detail: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[int] = mapped_column(Integer)
