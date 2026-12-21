"""Shapes for the rules, decisions, appeals and the transparency report."""

from pydantic import BaseModel, ConfigDict, Field

from app.common.schema import FrozenModel


class SiteRuleOut(FrozenModel):
    key: str
    title: str
    text: str


class SiteRulesResponse(FrozenModel):
    principle: str
    rules: list[SiteRuleOut]


class AppealOut(FrozenModel):
    status: str  # pending, upheld, overturned
    text: str
    note: str | None


class Decision(FrozenModel):
    id: int
    what: str
    about: str | None
    until: int | None
    rule: str | None
    reason: str | None
    decided_at: int
    can_appeal: bool
    appeal: AppealOut | None


class StandingResponse(FrozenModel):
    banned: bool
    suspended_until: int | None
    decisions: list[Decision]


class AppealIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(..., min_length=1, max_length=1_000)


class Count(FrozenModel):
    label: str
    count: int


class LogCodeResponse(FrozenModel):
    """The moderation log's code after record `number` (app/admin/chain.py)."""

    number: int
    code: str


class TransparencyResponse(FrozenModel):
    days: int
    # The moderation log's size and latest hash (app/admin/chain.py): note
    # them, and any later rewrite of the history shows.
    log_entries: int
    log_head: str
    actions: int
    by_rule: list[Count]
    by_action: list[Count]
    appeals: int
    appeals_waiting: int
    appeals_overturned: int
    appeals_by_same_moderator: int
