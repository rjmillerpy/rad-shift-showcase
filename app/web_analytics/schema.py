"""Request and response shapes for analytics collection."""

from pydantic import BaseModel, Field

from app.common.schema import FrozenModel

from .constants import MAX_EVENTS_PER_BATCH, MAX_PATH_LENGTH, Moment


class PageViewBatch(BaseModel):
    # Raw paths as the browser saw them; app/web_analytics/service.py cleans them.
    paths: list[str] = Field(..., min_length=1, max_length=MAX_EVENTS_PER_BATCH)

    model_config = {"str_max_length": MAX_PATH_LENGTH * 4}


class MomentIn(BaseModel):
    moment: Moment
    # The feed mode it happened in; unknown modes are stored as none.
    mode: str | None = Field(None, max_length=40)


class MomentBatch(BaseModel):
    moments: list[MomentIn] = Field(..., min_length=1, max_length=MAX_EVENTS_PER_BATCH)


class AcceptedResponse(FrozenModel):
    accepted: int


class ReadingOut(FrozenModel):
    """Long reads opened and finished (the admin traffic report)."""

    opened: int
    finished: int
    completion_rate: float | None


class StopsOut(FrozenModel):
    """Stopping points reached, and whether the reader left or asked for more."""

    reached: int
    left: int
    more: int
    left_rate: float | None
