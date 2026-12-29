import time
from enum import StrEnum

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.common.db import Base
from app.common.hidden_rows import INCLUDE_REMOVED as INCLUDE_REMOVED
from app.common.hidden_rows import hide_when_set

# Imported, not named by string: a process that loads posts without the widget
# routes (the engagement aggregator) must still be able to resolve the relationship.
from app.widgets.models import Widget

# A content warning's label ("spoilers", "violence"), shown before the post.
# Here, not in constants.py, which imports this module.
MAX_CONTENT_WARNING_LENGTH = 100
# A post topic, lowercased, without the "#" (app/posts/topics.py).
MAX_TOPIC_LENGTH = 50


class AiLabel(StrEnum):
    """Why a post carries the "AI-generated" label."""

    AUTHOR = "author"  # the author said so when posting
    CONTENT_CREDENTIALS = "content_credentials"  # an image's own metadata said so
    MODERATOR = "moderator"  # a moderator added it (logged)


class PostModel(Base):
    __tablename__ = "posts"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    text = Column(String, nullable=False)
    unix_timestamp = Column(Integer, index=True)
    post_metadata = Column(JSON)
    user = relationship("User", back_populates="posts")
    image_url = Column(String, nullable=True)
    image_urls = Column(JSON, nullable=True)  # Array of image URLs for multi-image posts
    # {original image URL: {"480": WebP URL, "1280": ..., "<its width>": the
    # original}}, every size it's available at, filled in after upload by the
    # media pipeline (app/media/); absent until then.
    image_variants = Column(JSON, nullable=True)
    video_url = Column(String, nullable=True)
    audio_url = Column(String, nullable=True)
    document_urls = Column(JSON, nullable=True)  # Array of document/file URLs
    likes = Column(Integer, default=0)
    reposts = Column(Integer, default=0)
    shares = Column(Integer, default=0)
    saves = Column(Integer, default=0)
    laughs = Column(Integer, default=0)
    media_metadata = Column(JSON, nullable=True)  # {duration_seconds, format, bitrate, dimensions}
    parent_post_id = Column(Integer, ForeignKey("posts.id"), nullable=True, index=True)
    is_draft = Column(Boolean, default=False, nullable=False)
    is_reply = Column(Boolean, default=False, nullable=False)
    # Shown in place of the post until the reader chooses to see it. Set by
    # the author, or by a moderator (logged as an admin action).
    content_warning = Column(String(MAX_CONTENT_WARNING_LENGTH), nullable=True)
    # Why the post is labelled AI-generated (an AiLabel value), or null.
    ai_label = Column(String(32), nullable=True)
    # Who marked it blackpill ("author" or "moderator"); hidden by default (app/safety/blackpill.py).
    blackpill = Column(String(16), nullable=True)
    # A reply's extras (app/posts/reply_extras.py): what it is doing
    # ("asking", "adding", "pushing_back", "joking") and where it comes from
    # ({"kind": "link", "url", "domain"} or {"kind": "quote", "text"}).
    reply_intent = Column(String(20), nullable=True)
    reply_source = Column(JSON, nullable=True)
    # When a moderator last dismissed its slop flags; earlier flags stop counting.
    slop_cleared_at = Column(Integer, nullable=True)
    # A moderator took it down. Hidden from every query (below)
    # rather than deleted, so a won appeal brings it back whole.
    removed_at = Column(Integer, nullable=True)
    # Its author deleted it: hidden the same way, then erased (purge.py).
    deleted_at = Column(Integer, nullable=True, index=True)
    # When its text was last changed after publishing (earlier texts: PostEdit).
    edited_at = Column(Integer, nullable=True)
    # A store widget shared in the post, played inside it. Only an approved
    # widget can be shared; the post stays if the widget is deleted.
    widget_id = Column(Integer, ForeignKey("widgets.id", ondelete="SET NULL"), nullable=True)

    widget = relationship(Widget, foreign_keys=[widget_id])

    parent_post = relationship(
        "PostModel",
        remote_side=[id],
        backref="quoted_children",
        foreign_keys=[parent_post_id],
    )

    __table_args__ = (Index("ix_posts_feed", "is_draft", "is_reply", "unix_timestamp"),)


def _now() -> int:
    return int(time.time())


class PostLike(Base):
    __tablename__ = "post_like"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    post_id = Column(Integer, ForeignKey("posts.id"), index=True)

    # When it happened: coordinated rings react in lockstep (app/integrity).
    created_at = Column(Integer, nullable=True, default=_now)

    __table_args__ = (UniqueConstraint("user_id", "post_id", name="user_post_like_uc"),)


class PostSeen(Base):
    """A post shown to a person in their home feed (app/posts/candidates.py).

    Old popular posts come back into the home feed only for people who haven't
    seen them. Rows are forgotten after SEEN_KEEP_SECONDS.
    """

    __tablename__ = "post_seen"

    user_id = Column(Integer, ForeignKey("users.id"), primary_key=True)
    post_id = Column(
        Integer, ForeignKey("posts.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    seen_at = Column(Integer, nullable=False, default=_now, index=True)


class Repost(Base):
    __tablename__ = "reposts"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    original_post_id = Column(Integer, ForeignKey("posts.id"), index=True)
    unix_timestamp = Column(Integer)

    user = relationship("User", back_populates="reposts")


class PostShare(Base):
    __tablename__ = "post_shares"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    post_id = Column(Integer, ForeignKey("posts.id"), index=True)
    timestamp = Column(Integer)

    __table_args__ = (UniqueConstraint("user_id", "post_id", name="unique_user_post_share"),)


class PostSave(Base):
    __tablename__ = "post_saves"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    post_id = Column(Integer, ForeignKey("posts.id"), index=True)

    # When it happened: coordinated rings react in lockstep (app/integrity).
    created_at = Column(Integer, nullable=True, default=_now)

    # "save for later": the post comes back once, at the top of a visit after
    # return_after, and returned_at records that it did. later False is a
    # plain save, kept until it's unsaved.
    later: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    return_after: Mapped[int | None] = mapped_column(Integer, nullable=True)
    returned_at: Mapped[int | None] = mapped_column(Integer, nullable=True)

    __table_args__ = (UniqueConstraint("user_id", "post_id", name="unique_user_post_save"),)


class PostLaugh(Base):
    __tablename__ = "post_laughs"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    post_id = Column(Integer, ForeignKey("posts.id"), index=True)

    # When it happened: coordinated rings react in lockstep (app/integrity).
    created_at = Column(Integer, nullable=True, default=_now)

    __table_args__ = (UniqueConstraint("user_id", "post_id", name="unique_user_post_laugh"),)


class PostReaction(Base):
    """A reaction that says something (app/posts/reactions.py): one per person
    per post, with an optional short note everyone can see."""

    __tablename__ = "post_reactions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), index=True)
    post_id: Mapped[int] = mapped_column(Integer, ForeignKey("posts.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    note: Mapped[str | None] = mapped_column(String(140), nullable=True)
    created_at: Mapped[int] = mapped_column(Integer, default=_now)

    __table_args__ = (UniqueConstraint("user_id", "post_id", name="unique_user_post_reaction"),)


class Slop(Base):
    __tablename__ = "slop"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    post_id = Column(Integer, ForeignKey("posts.id"), index=True, nullable=False)
    reason = Column(String, nullable=False)
    unix_timestamp = Column(Integer, nullable=False)

    __table_args__ = (UniqueConstraint("user_id", "post_id", name="unique_user_post_slop"),)


class PostTopic(Base):
    """One of a post's topics (app/posts/topics.py), for tailoring feeds."""

    __tablename__ = "post_topics"

    post_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("posts.id", ondelete="CASCADE"), primary_key=True
    )
    topic: Mapped[str] = mapped_column(String(MAX_TOPIC_LENGTH), primary_key=True, index=True)


class PostEdit(Base):
    """What a published post said before one of its edits."""

    __tablename__ = "post_edits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    post_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("posts.id", ondelete="CASCADE"), index=True
    )
    text: Mapped[str] = mapped_column(String)
    # When this text was replaced.
    replaced_at: Mapped[int] = mapped_column(Integer)


hide_when_set(PostModel, PostModel.removed_at, PostModel.deleted_at)
