"""Appeals, and permanent bans waiting for a second moderator."""

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.common.db import Base

PENDING = "pending"
UPHELD = "upheld"
OVERTURNED = "overturned"
CONFIRMED = "confirmed"
REJECTED = "rejected"


class Appeal(Base):
    __tablename__ = "moderation_appeals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # One appeal per decision.
    action_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("admin_actions.id", ondelete="CASCADE"), unique=True
    )
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    text: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12), index=True)
    created_at: Mapped[int] = mapped_column(Integer)
    decided_by: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"))
    decided_at: Mapped[int | None] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(String(500))
    # Decided by a moderator who made the decision, because there was nobody
    # else. Counted separately in the public report.
    same_moderator: Mapped[bool] = mapped_column(Boolean, default=False)


class BanProposal(Base):
    """A permanent ban one moderator asked for. It happens only if another agrees."""

    __tablename__ = "ban_proposals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    rule: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(Text)
    proposed_by: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"))
    created_at: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12), index=True)
    decided_by: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"))
    decided_at: Mapped[int | None] = mapped_column(Integer)
