"""Tables for "might be your thing" and "from the other side". All private to
the reader and erased with their account."""

from sqlalchemy import Boolean, ForeignKey, Integer, String, UniqueConstraint, true
from sqlalchemy.orm import Mapped, mapped_column

from app.common.db import Base

USERS = "users.id"


class PickLike(Base):
    """A pick someone said they were into: the only signal picks use."""

    __tablename__ = "pick_likes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey(USERS, ondelete="CASCADE"), index=True)
    item_id: Mapped[str] = mapped_column(String(40))
    at: Mapped[int] = mapped_column(Integer)

    __table_args__ = (UniqueConstraint("user_id", "item_id", name="unique_pick_like"),)


class PickShown(Base):
    """The pair someone was shown on a day (their date), for "past picks"."""

    __tablename__ = "picks_shown"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey(USERS, ondelete="CASCADE"))
    day: Mapped[str] = mapped_column(String(10))
    puzzle_id: Mapped[str] = mapped_column(String(40))
    story_id: Mapped[str] = mapped_column(String(40))

    __table_args__ = (UniqueConstraint("user_id", "day", name="unique_picks_shown_day"),)


class PickSettings(Base):
    """No row means personal picks (the default)."""

    __tablename__ = "pick_settings"

    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey(USERS, ondelete="CASCADE"), primary_key=True
    )
    personal: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())


class OtherSideShown(Base):
    """The day's "from the other side" post for a reader, and "fewer like this"."""

    __tablename__ = "other_side_shown"

    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey(USERS, ondelete="CASCADE"), primary_key=True
    )
    day: Mapped[int] = mapped_column(Integer)  # unix day (UTC)
    post_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("posts.id", ondelete="SET NULL")
    )
    fewer_until: Mapped[int | None] = mapped_column(Integer)
