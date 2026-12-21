"""Groups of accounts found acting in lockstep (app/integrity/coordination.py)."""

from sqlalchemy import JSON, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.common.db import Base

OPEN = "open"  # found; its reactions are damped until a moderator decides
CONFIRMED = "confirmed"  # a moderator agrees it's coordinated; still damped
CLEARED = "cleared"  # a moderator found ordinary people; no longer damped


class CoordinationCluster(Base):
    __tablename__ = "coordination_clusters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    detected_at: Mapped[int] = mapped_column(Integer, index=True)
    status: Mapped[str] = mapped_column(String(20), index=True, default=OPEN)
    # User ids, sorted. Not foreign keys: the record outlives the accounts.
    members: Mapped[list] = mapped_column(JSON)
    # How many posts the closest pair reacted to within minutes of each other.
    shared_posts: Mapped[int] = mapped_column(Integer)
    evidence: Mapped[dict | None] = mapped_column(JSON)
    reviewed_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL")
    )
    reviewed_at: Mapped[int | None] = mapped_column(Integer)
