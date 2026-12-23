"""Tables for learning in group chats: the month's thing and the board.

What a person wrote (bits, suggestions, pins, edits, strings, votes) goes with
their account, like their group messages; a month or board they started stays
with the group (app/account/data_map.py).
"""

from sqlalchemy import JSON, Float, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.common.db import Base

from .constants import (
    MAX_BIT_PROMPT,
    MAX_BOARD_QUESTION,
    MAX_LINK_LABEL,
    MAX_MONTH_BLURB,
    MAX_MONTH_TITLE,
    MAX_PIN_NOTE,
    MAX_PIN_QUOTE,
    MAX_PIN_TITLE,
    MAX_STRING_NOTE,
    MAX_URL,
)

USERS = "users.id"
CHATS = "group_chats.id"


class GroupMonth(Base):
    """A group's thing for one month ("YYYY-MM")."""

    __tablename__ = "group_months"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[int] = mapped_column(Integer, ForeignKey(CHATS, ondelete="CASCADE"))
    month: Mapped[str] = mapped_column(String(7))
    title: Mapped[str] = mapped_column(String(MAX_MONTH_TITLE))
    blurb: Mapped[str | None] = mapped_column(String(MAX_MONTH_BLURB))
    created_by: Mapped[int | None] = mapped_column(Integer, ForeignKey(USERS, ondelete="SET NULL"))
    created_at: Mapped[int] = mapped_column(Integer)

    __table_args__ = (UniqueConstraint("chat_id", "month", name="unique_group_month"),)


class MonthBit(Base):
    """A week's small thing to try, in a month."""

    __tablename__ = "group_month_bits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    month_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("group_months.id", ondelete="CASCADE"), index=True
    )
    prompt: Mapped[str] = mapped_column(String(MAX_BIT_PROMPT))
    link_url: Mapped[str | None] = mapped_column(String(MAX_URL))
    link_label: Mapped[str | None] = mapped_column(String(MAX_LINK_LABEL))
    created_by: Mapped[int] = mapped_column(Integer, ForeignKey(USERS, ondelete="CASCADE"))
    created_at: Mapped[int] = mapped_column(Integer)
    week_of: Mapped[int] = mapped_column(Integer)


class MonthJoin(Base):
    """Someone who joined a month. Only they see it."""

    __tablename__ = "group_month_joins"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    month_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("group_months.id", ondelete="CASCADE")
    )
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey(USERS, ondelete="CASCADE"), index=True)

    __table_args__ = (UniqueConstraint("month_id", "user_id", name="unique_month_join"),)


class MonthSuggestion(Base):
    """An idea for a coming month; the most-voted becomes the next one."""

    __tablename__ = "group_month_suggestions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[int] = mapped_column(Integer, ForeignKey(CHATS, ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(MAX_MONTH_TITLE))
    blurb: Mapped[str | None] = mapped_column(String(MAX_MONTH_BLURB))
    suggested_by: Mapped[int] = mapped_column(Integer, ForeignKey(USERS, ondelete="CASCADE"))
    created_at: Mapped[int] = mapped_column(Integer)
    # Set when it became a month; it then leaves the open list.
    used_at: Mapped[int | None] = mapped_column(Integer)


class SuggestionVote(Base):
    __tablename__ = "group_month_votes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    suggestion_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("group_month_suggestions.id", ondelete="CASCADE")
    )
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey(USERS, ondelete="CASCADE"), index=True)

    __table_args__ = (UniqueConstraint("suggestion_id", "user_id", name="unique_suggestion_vote"),)


class Board(Base):
    """A shared research board: one question, with claims and sources pinned to it."""

    __tablename__ = "group_boards"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[int] = mapped_column(Integer, ForeignKey(CHATS, ondelete="CASCADE"), index=True)
    question: Mapped[str] = mapped_column(String(MAX_BOARD_QUESTION))
    created_by: Mapped[int | None] = mapped_column(Integer, ForeignKey(USERS, ondelete="SET NULL"))
    created_at: Mapped[int] = mapped_column(Integer)
    updated_at: Mapped[int] = mapped_column(Integer)


class BoardPin(Base):
    __tablename__ = "group_board_pins"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    board_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("group_boards.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(8))
    title: Mapped[str] = mapped_column(String(MAX_PIN_TITLE))
    quote: Mapped[str | None] = mapped_column(String(MAX_PIN_QUOTE))
    link_url: Mapped[str | None] = mapped_column(String(MAX_URL))
    link_label: Mapped[str | None] = mapped_column(String(MAX_LINK_LABEL))
    note: Mapped[str | None] = mapped_column(String(MAX_PIN_NOTE))
    x: Mapped[float | None] = mapped_column(Float)
    y: Mapped[float | None] = mapped_column(Float)
    pinned_by: Mapped[int] = mapped_column(Integer, ForeignKey(USERS, ondelete="CASCADE"))
    created_at: Mapped[int] = mapped_column(Integer)
    edited_at: Mapped[int | None] = mapped_column(Integer)
    # Removed pins stay for their history; they leave the board.
    removed_at: Mapped[int | None] = mapped_column(Integer)


class PinEdit(Base):
    """What a pin said before an edit, and who changed it."""

    __tablename__ = "group_board_pin_edits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pin_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("group_board_pins.id", ondelete="CASCADE"), index=True
    )
    edited_by: Mapped[int] = mapped_column(Integer, ForeignKey(USERS, ondelete="CASCADE"))
    at: Mapped[int] = mapped_column(Integer)
    before: Mapped[dict] = mapped_column(JSON)


class BoardString(Base):
    """A source tied to a claim: it backs it, or cuts against it."""

    __tablename__ = "group_board_strings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    board_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("group_boards.id", ondelete="CASCADE")
    )
    source_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("group_board_pins.id", ondelete="CASCADE")
    )
    claim_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("group_board_pins.id", ondelete="CASCADE")
    )
    stance: Mapped[str] = mapped_column(String(8))
    note: Mapped[str | None] = mapped_column(String(MAX_STRING_NOTE))
    added_by: Mapped[int] = mapped_column(Integer, ForeignKey(USERS, ondelete="CASCADE"))
    created_at: Mapped[int] = mapped_column(Integer)

    __table_args__ = (
        UniqueConstraint("source_id", "claim_id", name="unique_board_string"),
        Index("ix_group_board_strings_board", "board_id"),
    )
