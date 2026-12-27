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
    # None: an ordinary group; "announce": named posters, everyone else reads and replies in threads.
    kind: Mapped[str | None] = mapped_column(String(10))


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
    __table_args__ = (
        Index("ix_group_messages_chat_id_id", "chat_id", "id"),
        Index("ix_group_messages_chat_channel_id", "chat_id", "channel_id", "id"),
    )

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
    # Null: main chat. A thread reply carries its root's channel too.
    channel_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("group_channels.id", ondelete="SET NULL")
    )
    # The message this one answers inside a thread (one level deep).
    thread_of: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("group_messages.id", ondelete="SET NULL"), index=True
    )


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


class GroupTools(Base):
    """Optional chat tools, all off until an owner or admin turns one on (slice 2)."""

    __tablename__ = "group_tools"

    chat_id: Mapped[int] = mapped_column(
        Integer, ForeignKey(CHATS, ondelete="CASCADE"), primary_key=True
    )
    channels: Mapped[bool] = mapped_column(Boolean, default=False)
    threads: Mapped[bool] = mapped_column(Boolean, default=False)
    polls_events: Mapped[bool] = mapped_column(Boolean, default=False)
    pins: Mapped[bool] = mapped_column(Boolean, default=False)
    widgets: Mapped[bool] = mapped_column(Boolean, default=False)
    games: Mapped[bool] = mapped_column(Boolean, default=False)
    # Off: only the owner and admins add, rename, remove and restore widgets.
    widgets_open: Mapped[bool] = mapped_column(Boolean, default=False)


class GroupChannel(Base):
    """A named part of a chat. Main chat is no row: messages with no channel."""

    __tablename__ = "group_channels"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[int] = mapped_column(Integer, ForeignKey(CHATS, ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(40))
    position: Mapped[int] = mapped_column(Integer)
    created_by: Mapped[int | None] = mapped_column(Integer, ForeignKey(USERS, ondelete="SET NULL"))
    created_at: Mapped[int] = mapped_column(Integer)
    archived_at: Mapped[int | None] = mapped_column(Integer)  # read-only, kept, restorable


class GroupSlowMode(Base):
    """One wait between sends, per person, in main chat (channel 0) or one channel."""

    __tablename__ = "group_slow_modes"
    __table_args__ = (UniqueConstraint("chat_id", "channel_key", name="uq_group_slow_mode"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[int] = mapped_column(Integer, ForeignKey(CHATS, ondelete="CASCADE"))
    channel_key: Mapped[int] = mapped_column(Integer)  # 0: main chat
    seconds: Mapped[int] = mapped_column(Integer)
    until: Mapped[int | None] = mapped_column(Integer)  # null: kept on until turned off
    rule: Mapped[str] = mapped_column(String(260))
    set_by: Mapped[int | None] = mapped_column(Integer, ForeignKey(USERS, ondelete="SET NULL"))


class GroupPin(Base):
    __tablename__ = "group_pins"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[int] = mapped_column(Integer, ForeignKey(CHATS, ondelete="CASCADE"), index=True)
    message_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("group_messages.id", ondelete="CASCADE"), unique=True
    )
    pinned_by: Mapped[int | None] = mapped_column(Integer, ForeignKey(USERS, ondelete="SET NULL"))
    created_at: Mapped[int] = mapped_column(Integer)


class GroupThread(Base):
    """A thread exists once its first reply does; admins can close it under a rule."""

    __tablename__ = "group_threads"

    root_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("group_messages.id", ondelete="CASCADE"), primary_key=True
    )
    chat_id: Mapped[int] = mapped_column(Integer, ForeignKey(CHATS, ondelete="CASCADE"), index=True)
    replies: Mapped[int] = mapped_column(Integer, default=0)
    last_reply_at: Mapped[int | None] = mapped_column(Integer)
    closed_at: Mapped[int | None] = mapped_column(Integer)
    closed_by: Mapped[int | None] = mapped_column(Integer, ForeignKey(USERS, ondelete="SET NULL"))
    closed_rule: Mapped[str | None] = mapped_column(String(260))
    # In an announcement chat a poster opens the thread before anyone can reply.
    opened_by: Mapped[int | None] = mapped_column(Integer, ForeignKey(USERS, ondelete="SET NULL"))


class GroupPoll(Base):
    """A casual chat poll: secret ballots, results only once it closes. Never a moderation vote."""

    __tablename__ = "group_polls"

    message_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("group_messages.id", ondelete="CASCADE"), primary_key=True
    )
    chat_id: Mapped[int] = mapped_column(Integer, ForeignKey(CHATS, ondelete="CASCADE"), index=True)
    options: Mapped[list] = mapped_column(JSON)  # frozen once posted
    closes_at: Mapped[int] = mapped_column(Integer)
    cancelled_at: Mapped[int | None] = mapped_column(Integer)


class GroupPollBallot(Base):
    __tablename__ = "group_poll_ballots"
    __table_args__ = (UniqueConstraint("poll_id", "user_id", name="uq_group_poll_ballot"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    poll_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("group_polls.message_id", ondelete="CASCADE")
    )
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey(USERS, ondelete="CASCADE"), index=True)
    choice: Mapped[int] = mapped_column(Integer)


class GroupEvent(Base):
    """An event card: one instant, shown in each reader's own time zone."""

    __tablename__ = "group_events"

    message_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("group_messages.id", ondelete="CASCADE"), primary_key=True
    )
    chat_id: Mapped[int] = mapped_column(Integer, ForeignKey(CHATS, ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(80))
    starts_at: Mapped[int] = mapped_column(Integer)
    ends_at: Mapped[int] = mapped_column(Integer)
    time_zone: Mapped[str] = mapped_column(String(64))  # the host's, e.g. America/Chicago
    location: Mapped[str | None] = mapped_column(String(120))
    changed_at: Mapped[int | None] = mapped_column(Integer)
    change_note: Mapped[str | None] = mapped_column(String(200))
    cancelled_at: Mapped[int | None] = mapped_column(Integer)


class GroupRsvp(Base):
    """Private: only the person sees their answer; the host sees totals at most."""

    __tablename__ = "group_rsvps"
    __table_args__ = (UniqueConstraint("event_id", "user_id", name="uq_group_rsvp"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("group_events.message_id", ondelete="CASCADE")
    )
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey(USERS, ondelete="CASCADE"), index=True)
    answer: Mapped[str] = mapped_column(String(8))  # going, maybe, cant
    reconfirm: Mapped[bool] = mapped_column(Boolean, default=False)  # the event changed since


class GroupPoster(Base):
    """Someone the owner named as able to post in an announcement chat."""

    __tablename__ = "group_posters"
    __table_args__ = (UniqueConstraint("chat_id", "user_id", name="uq_group_poster"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[int] = mapped_column(Integer, ForeignKey(CHATS, ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey(USERS, ondelete="CASCADE"), index=True)
    granted_by: Mapped[int | None] = mapped_column(Integer, ForeignKey(USERS, ondelete="SET NULL"))
    granted_at: Mapped[int] = mapped_column(Integer)


class GroupWidget(Base):
    """One shared copy of a list, tally or note that belongs to the chat (slice 3).

    data holds the contents: {"items": [...]} for a list, {"counters": [...]}
    for a tally, {"text": ...} for a note. Edits never post into the chat.
    """

    __tablename__ = "group_widgets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[int] = mapped_column(Integer, ForeignKey(CHATS, ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(10))
    name: Mapped[str] = mapped_column(String(60))
    data: Mapped[dict] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(Integer, default=1)
    # Hands out item and counter ids, so a removed one's id is never reused.
    next_id: Mapped[int] = mapped_column(Integer, default=1)
    created_by: Mapped[int | None] = mapped_column(Integer, ForeignKey(USERS, ondelete="SET NULL"))
    created_at: Mapped[int] = mapped_column(Integer)
    updated_by: Mapped[int | None] = mapped_column(Integer, ForeignKey(USERS, ondelete="SET NULL"))
    updated_at: Mapped[int] = mapped_column(Integer)
    archived_at: Mapped[int | None] = mapped_column(Integer)
    archived_by: Mapped[int | None] = mapped_column(Integer, ForeignKey(USERS, ondelete="SET NULL"))


class GroupGame(Base):
    """A game of one letter over between two members (slice 3).

    Asked first; the card message exists only once the partner accepts. moves:
    [{"by": user id, "word": str or None for a pass, "at": unix time}].
    """

    __tablename__ = "group_games"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[int] = mapped_column(Integer, ForeignKey(CHATS, ondelete="CASCADE"), index=True)
    message_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("group_messages.id", ondelete="CASCADE"), unique=True
    )
    started_by: Mapped[int] = mapped_column(Integer, ForeignKey(USERS, ondelete="CASCADE"))
    partner: Mapped[int] = mapped_column(Integer, ForeignKey(USERS, ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(10))
    opening: Mapped[str] = mapped_column(String(8))
    moves: Mapped[list] = mapped_column(JSON)
    turn: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[int] = mapped_column(Integer)
    ended_by: Mapped[int | None] = mapped_column(Integer, ForeignKey(USERS, ondelete="SET NULL"))
    ended_at: Mapped[int | None] = mapped_column(Integer)
