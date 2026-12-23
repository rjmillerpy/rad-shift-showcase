"""Shapes for this month and the board (contract: Phase 4 slice 1 API)."""

from pydantic import BaseModel, Field, field_validator

from app.common.schema import FrozenModel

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
    PinKind,
    Stance,
)


def _blank_to_none(value: str | None) -> str | None:
    """Empty or spaces clears an optional field."""
    stripped = (value or "").strip()
    return stripped or None


def _required_text(value: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError("can't be empty")
    return stripped


def _web_link(value: str | None) -> str | None:
    """Only http(s) links, never fetched by the server."""
    value = _blank_to_none(value)
    if value is not None and not value.lower().startswith(("http://", "https://")):
        raise ValueError("links start with http:// or https://")
    return value


# --- This month ---


class SuggestionRequest(BaseModel):
    title: str = Field(..., max_length=MAX_MONTH_TITLE)
    blurb: str | None = Field(None, max_length=MAX_MONTH_BLURB)

    _title = field_validator("title")(_required_text)
    _blurb = field_validator("blurb")(_blank_to_none)


class StartRequest(BaseModel):
    suggestion_id: int


class BitRequest(BaseModel):
    prompt: str = Field(..., max_length=MAX_BIT_PROMPT)
    link_url: str | None = Field(None, max_length=MAX_URL)
    link_label: str | None = Field(None, max_length=MAX_LINK_LABEL)

    _prompt = field_validator("prompt")(_required_text)
    _url = field_validator("link_url")(_web_link)
    _label = field_validator("link_label")(_blank_to_none)


class BitOut(FrozenModel):
    id: int
    prompt: str
    link_url: str | None
    link_label: str | None
    created_at: int
    week_of: int


class SuggestionOut(FrozenModel):
    id: int
    title: str
    blurb: str | None
    by: str
    votes: int
    voted: bool
    mine: bool


class CurrentOut(FrozenModel):
    id: int
    title: str
    blurb: str | None
    month: str
    joined: bool
    this_week: BitOut | None
    earlier_bits: list[BitOut]


class EarlierMonth(FrozenModel):
    title: str
    month: str


class MonthResponse(FrozenModel):
    current: CurrentOut | None
    suggestions: list[SuggestionOut]
    earlier: list[EarlierMonth]


# --- The board ---


class BoardRequest(BaseModel):
    question: str = Field(..., max_length=MAX_BOARD_QUESTION)

    _question = field_validator("question")(_required_text)


class PinFields(BaseModel):
    quote: str | None = Field(None, max_length=MAX_PIN_QUOTE)
    link_url: str | None = Field(None, max_length=MAX_URL)
    link_label: str | None = Field(None, max_length=MAX_LINK_LABEL)
    note: str | None = Field(None, max_length=MAX_PIN_NOTE)
    x: float | None = Field(None, ge=0, le=1)
    y: float | None = Field(None, ge=0, le=1)

    _blank = field_validator("quote", "link_label", "note")(_blank_to_none)
    _url = field_validator("link_url")(_web_link)


class PinRequest(PinFields):
    kind: PinKind
    title: str = Field(..., max_length=MAX_PIN_TITLE)

    _title = field_validator("title")(_required_text)


class PinPatch(PinFields):
    title: str | None = Field(None, max_length=MAX_PIN_TITLE)

    _title = field_validator("title")(_blank_to_none)


class StringRequest(BaseModel):
    source_id: int
    claim_id: int
    stance: Stance
    note: str | None = Field(None, max_length=MAX_STRING_NOTE)

    _note = field_validator("note")(_blank_to_none)


class PinOut(FrozenModel):
    id: int
    kind: str
    title: str
    quote: str | None
    link_url: str | None
    link_label: str | None
    note: str | None
    by: str
    at: int
    edited: bool
    x: float | None
    y: float | None


class StringOut(FrozenModel):
    id: int
    source_id: int
    claim_id: int
    stance: str
    note: str | None
    by: str


class BoardOut(FrozenModel):
    id: int
    question: str
    created_by: str
    created_at: int
    updated_at: int
    pins: list[PinOut]
    strings: list[StringOut]


class BoardSummary(FrozenModel):
    id: int
    question: str
    pins: int
    updated_at: int


class BoardsResponse(FrozenModel):
    boards: list[BoardSummary]


class PinEditOut(FrozenModel):
    by: str
    at: int
    before: dict


class PinHistoryResponse(FrozenModel):
    edits: list[PinEditOut]
