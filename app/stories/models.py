"""Stories and who has seen them."""

from sqlalchemy import Column, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import relationship

from app.common.db import Base


class Story(Base):
    __tablename__ = "stories"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    text = Column(String(280), nullable=True)
    background = Column(String(20), nullable=False, default="midnight")
    image_url = Column(String(500), nullable=True)
    # A store widget that plays in the story (shown only while still approved).
    widget_id = Column(Integer, ForeignKey("widgets.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(Integer, nullable=False)
    expires_at = Column(Integer, nullable=False, index=True)
    removed_at = Column(Integer, nullable=True)  # a moderator took it down

    widget = relationship("Widget", lazy="joined")


class StoryView(Base):
    __tablename__ = "story_views"
    __table_args__ = (UniqueConstraint("story_id", "viewer_id", name="uq_story_view"),)

    id = Column(Integer, primary_key=True)
    story_id = Column(
        Integer, ForeignKey("stories.id", ondelete="CASCADE"), index=True, nullable=False
    )
    viewer_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    unix_timestamp = Column(Integer, nullable=False)
