"""Story request and response shapes."""

from typing import Literal

from app.common.schema import FrozenModel

Background = Literal["midnight", "plum", "ember", "forest", "ocean", "slate", "berry", "ink"]


class StoryWidget(FrozenModel):
    id: int
    title: str
    icon_emoji: str | None = None
    width: int | None = None
    height: int | None = None


class StoryOut(FrozenModel):
    id: int
    username: str
    text: str | None = None
    background: Background
    background_color: str
    image_url: str | None = None
    widget: StoryWidget | None = None
    created_at: int
    expires_at: int
    seen: bool = False  # by the person asking
    is_mine: bool = False


class StoriesResponse(FrozenModel):
    stories: list[StoryOut]


class StoryViewer(FrozenModel):
    username: str
    viewed_at: int


class StoryViewersResponse(FrozenModel):
    viewers: list[StoryViewer]
    count: int


class StoryStatus(FrozenModel):
    status: str
