"""Request and response shapes for the sign-up steps."""

from pydantic import BaseModel, Field

from app.common.schema import FrozenModel

from .service import MAX_PICK_LENGTH, MAX_PICKS


class PicksIn(BaseModel):
    picks: list[str] = Field(default_factory=list, max_length=MAX_PICKS)

    def cleaned(self) -> list[str]:
        return [p[: MAX_PICK_LENGTH * 2] for p in self.picks]


class TopicsOut(FrozenModel):
    topics: list[str]


class InterestsOut(FrozenModel):
    preferred_categories: list[str]


class Suggestion(FrozenModel):
    username: str
    bio: str | None
    profile_picture_url: str | None
    automated: bool
    topics: list[str]
    reason: str  # "posts about climbing and film"


class SuggestionsOut(FrozenModel):
    accounts: list[Suggestion]
