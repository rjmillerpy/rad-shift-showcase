"""Learning's tables: recall cards and answers, calls, and settings."""

from sqlalchemy import Boolean, Float, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.common.db import Base

from .constants import MAX_CALL_LENGTH, MAX_NOTE_LENGTH, MAX_QUESTION_LENGTH, START_EASE

USERS = "users.id"
POSTS = "posts.id"


class RecallCard(Base):
    """A saved post its saver asked to bring back as a question."""

    __tablename__ = "recall_cards"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey(USERS, ondelete="CASCADE"))
    post_id: Mapped[int] = mapped_column(Integer, ForeignKey(POSTS, ondelete="CASCADE"), index=True)
    # The saver's own question, or None ("what was this one about?").
    question: Mapped[str | None] = mapped_column(String(MAX_QUESTION_LENGTH))
    created_at: Mapped[int] = mapped_column(Integer)
    due_at: Mapped[int] = mapped_column(Integer)
    interval_days: Mapped[float] = mapped_column(Float, default=0.0)
    ease: Mapped[float] = mapped_column(Float, default=START_EASE)
    got_it_count: Mapped[int] = mapped_column(Integer, default=0)
    # When it was last the day's card, and when it was last answered.
    shown_at: Mapped[int | None] = mapped_column(Integer)
    answered_at: Mapped[int | None] = mapped_column(Integer)

    __table_args__ = (
        UniqueConstraint("user_id", "post_id", name="unique_user_post_recall"),
        Index("ix_recall_cards_user_due", "user_id", "due_at"),
    )


class RecallAnswer(Base):
    """One "got it" / "not yet", kept for looking back (unless the person
    turned recording off)."""

    __tablename__ = "recall_answers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey(USERS, ondelete="CASCADE"))
    post_id: Mapped[int] = mapped_column(Integer, ForeignKey(POSTS, ondelete="CASCADE"))
    result: Mapped[str] = mapped_column(String(12))
    at: Mapped[int] = mapped_column(Integer)

    __table_args__ = (Index("ix_recall_answers_user_at", "user_id", "at"),)


class Call(Base):
    """A prediction: "i think this happens by march", settled when it's due."""

    __tablename__ = "learning_calls"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey(USERS, ondelete="CASCADE"))
    post_id: Mapped[int | None] = mapped_column(Integer, ForeignKey(POSTS, ondelete="SET NULL"))
    text: Mapped[str] = mapped_column(String(MAX_CALL_LENGTH))
    confidence: Mapped[str | None] = mapped_column(String(12))
    created_at: Mapped[int] = mapped_column(Integer)
    due_at: Mapped[int] = mapped_column(Integer)
    settled_at: Mapped[int | None] = mapped_column(Integer)
    outcome: Mapped[str | None] = mapped_column(String(10))
    note: Mapped[str | None] = mapped_column(String(MAX_NOTE_LENGTH))

    __table_args__ = (Index("ix_learning_calls_user_due", "user_id", "due_at"),)


class LearningSettings(Base):
    """A person's learning switches. No row means the defaults (both on)."""

    __tablename__ = "learning_settings"

    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey(USERS, ondelete="CASCADE"), primary_key=True
    )
    recall_on: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    record_activity: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
