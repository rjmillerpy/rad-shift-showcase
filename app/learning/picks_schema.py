"""Shapes for picks and the other side (contract: Phase 4 slice 2 API)."""

from app.common.schema import FrozenModel
from app.posts.schema import PostResponse


class PickOut(FrozenModel):
    id: str
    kind: str
    title: str
    teaser: str
    body: str
    hint: str | None
    answer: str | None
    art: str
    liked: bool
    why: str | None


class PicksResponse(FrozenModel):
    puzzle: PickOut
    story: PickOut
    personal: bool


class PastPick(FrozenModel):
    day: str
    puzzle: PickOut
    story: PickOut


class PastPicksResponse(FrozenModel):
    picks: list[PastPick]


class PicksSettings(FrozenModel):
    personal: bool


class OtherSideResponse(FrozenModel):
    post: PostResponse | None


class WhyResponse(FrozenModel):
    text: str
