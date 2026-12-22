"""Request and response shapes for learning (contract: Phase 3 API)."""

from pydantic import BaseModel, Field, field_validator

from app.common.schema import FrozenModel

from .constants import (
    MAX_CALL_LENGTH,
    MAX_NOTE_LENGTH,
    MAX_QUESTION_LENGTH,
    Confidence,
    Outcome,
    RecallResult,
)


def _blank_to_none(value: str | None) -> str | None:
    stripped = (value or "").strip()
    return stripped or None


class CardRequest(BaseModel):
    post_id: int
    question: str | None = Field(None, max_length=MAX_QUESTION_LENGTH)

    _clean_question = field_validator("question")(_blank_to_none)


class AnswerRequest(BaseModel):
    result: RecallResult


class CallRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=MAX_CALL_LENGTH)
    due_at: int
    confidence: Confidence | None = None
    post_id: int | None = None


class SettleRequest(BaseModel):
    outcome: Outcome
    note: str | None = Field(None, max_length=MAX_NOTE_LENGTH)

    _clean_note = field_validator("note")(_blank_to_none)


class SettingsBody(BaseModel):
    recall_on: bool
    record_activity: bool


class ClubRequest(BaseModel):
    post_id: int


class CardResponse(FrozenModel):
    id: int
    post_id: int
    question: str | None
    due_at: int
    created_at: int


class TodayCard(FrozenModel):
    id: int
    post_id: int
    question: str | None
    excerpt: str
    author_username: str
    saved_at: int


class TodayResponse(FrozenModel):
    card: TodayCard | None


class AnswerResponse(FrozenModel):
    next_due_at: int


class Connection(FrozenModel):
    post_id: int
    excerpt: str


class SaveItem(FrozenModel):
    post_id: int
    excerpt: str
    author_username: str
    saved_at: int
    coming_back: bool
    connects_to: list[Connection]


class TopicGroup(FrozenModel):
    topic: str
    saves: list[SaveItem]


class LibraryResponse(FrozenModel):
    topics: list[TopicGroup]
    other: list[SaveItem]


class CallResponse(FrozenModel):
    id: int
    text: str
    confidence: str | None
    post_id: int | None
    post_excerpt: str | None
    created_at: int
    due_at: int
    settled_at: int | None
    outcome: str | None
    note: str | None


class CallsResponse(FrozenModel):
    due: list[CallResponse]
    open: list[CallResponse]
    settled: list[CallResponse]


class CameBack(FrozenModel):
    post_id: int
    excerpt: str
    at: int


class Stuck(FrozenModel):
    post_id: int
    question: str | None
    excerpt: str
    at: int


class Calibration(FrozenModel):
    confidence: str
    happened: int
    total: int


class LookingBackResponse(FrozenModel):
    came_back: list[CameBack]
    stuck: list[Stuck]
    settled: list[CallResponse]
    calibration: Calibration | None


class SettingsResponse(FrozenModel):
    recall_on: bool
    record_activity: bool


class ClubResponse(FrozenModel):
    chat_id: int
    post_id: int
    title: str
    member_count: int
    members: list[str]
    last_message_at: int | None


class ClubsResponse(FrozenModel):
    clubs: list[ClubResponse]
