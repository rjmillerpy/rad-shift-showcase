from enum import StrEnum

from sqlalchemy import JSON, Column, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.common.db import Base

# A new report, waiting for a moderator; moderators then review or dismiss it.
REPORT_STATUS_PENDING = "pending"


class ReportTarget(StrEnum):
    """What a report is about. Exactly one of the matching id columns is set."""

    POST = "post"  # post_id (its images included)
    BLOG = "blog"  # blog_id
    PROFILE_PICTURE = "profile_picture"  # reported_user_id
    PROFILE_BANNER = "profile_banner"  # reported_user_id
    PROFILE_CANVAS = "profile_canvas"  # reported_user_id
    STORY = "story"  # story_id (reported_user_id is its owner)
    # dm_message_id (reported_user_id is the sender). DMs are end-to-end
    # encrypted: `evidence` holds the text the reporter revealed, which the
    # server checked against the stored ciphertext (app/dm/franking.py).
    MESSAGE = "message"
    # Group chats (app/groups). `evidence` keeps the messages around what was
    # reported, as the reporter could read them, even if they're deleted later.
    CHAT_MESSAGE = "chat_message"  # group_message_id (reported_user_id is the sender)
    CHAT_MEMBER = "chat_member"  # reported_user_id, in group_chat_id
    CHAT = "chat"  # group_chat_id
    CHAT_BANS = "chat_bans"  # reported_user_id: an admin who hit the ban limit in group_chat_id


class AdminAction(Base):
    """Audit log for admin actions."""

    __tablename__ = "admin_actions"

    id = Column(Integer, primary_key=True)
    admin_user_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    action_type = Column(String(50), nullable=False)  # ban_user, delete_post, approve_blog, etc.
    target_type = Column(String(50), nullable=False)  # user, post, blog, report
    target_id = Column(Integer, nullable=False)
    reason = Column(Text, nullable=True)
    # Whose content or account it was, and the site rule cited: what that
    # person is shown, and can appeal (app/moderation).
    affected_user_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=True)
    rule = Column(String(20), nullable=True)
    action_metadata = Column(JSON, nullable=True)
    unix_timestamp = Column(Integer, nullable=False)
    # A hash chain over the log (app/admin/chain.py), set on insert.
    prev_hash: Mapped[str | None] = mapped_column(String(64))
    entry_hash: Mapped[str | None] = mapped_column(String(64), unique=True)


class Report(Base):
    """User-submitted reports on posts, blog posts, profile pictures and banners."""

    __tablename__ = "reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Null: raised by RadShift itself (a chat admin hitting the ban limit).
    reporter_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id"), index=True
    )
    target_type: Mapped[str] = mapped_column(String(20), default=ReportTarget.POST.value)
    post_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("posts.id"), index=True)
    blog_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("blog_posts.id"), index=True)
    reported_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id"), index=True
    )
    story_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("stories.id", ondelete="SET NULL"), index=True
    )
    dm_message_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("dm_messages.id", ondelete="SET NULL"), index=True
    )
    group_chat_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("group_chats.id", ondelete="SET NULL"), index=True
    )
    group_message_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("group_messages.id", ondelete="SET NULL"), index=True
    )
    evidence: Mapped[str | None] = mapped_column(Text, nullable=True)
    reason: Mapped[str] = mapped_column(String(500))
    # pending, reviewed, dismissed
    status: Mapped[str] = mapped_column(String(20), default=REPORT_STATUS_PENDING)
    unix_timestamp: Mapped[int] = mapped_column(Integer)
    reviewed_by: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"))
    reviewed_at: Mapped[int | None] = mapped_column(Integer)


class CustomGraph(Base):
    """User-created custom graph definitions (Grafana-like)."""

    __tablename__ = "custom_graphs"

    id = Column(Integer, primary_key=True)
    admin_user_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    title = Column(String(200), nullable=False)
    graph_type = Column(String(30), nullable=False)  # line, bar, pie, scatter, area, table
    data_source = Column(String(50), nullable=False)  # posts, users, engagement, blogs, reports
    x_axis = Column(String(100), nullable=False)  # field name for x-axis
    y_axis = Column(String(100), nullable=False)  # field name or aggregation for y-axis
    filters = Column(JSON, nullable=True)  # optional filters
    group_by = Column(String(100), nullable=True)  # optional grouping
    time_range = Column(String(20), default="7d", nullable=False)  # 1d, 7d, 30d, 90d, all
    created_at = Column(Integer, nullable=False)


# Registers the hash chain's insert hook wherever the models are used.
from app.admin import chain as _chain  # noqa: E402, F401
