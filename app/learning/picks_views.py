"""Might be your thing and from the other side, under /learning (Phase 4 slice 2 API)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response
from sqlalchemy.orm import Session

from app.auth.models import User
from app.common.db import get_db
from app.common.deps import verified_user

from . import other_side, picks
from .constants import MAX_PICK_SKIP
from .picks_schema import (
    OtherSideResponse,
    PastPicksResponse,
    PickOut,
    PicksResponse,
    PicksSettings,
    WhyResponse,
)

picks_router = APIRouter()
NO_CONTENT = 204
ITEM_ID = r"^[a-z0-9-]{1,40}$"


@picks_router.get("/picks")
def todays_picks(
    day: str = Query(..., pattern=r"^\d{4}-\d{2}-\d{2}$"),
    skip: int = Query(0, ge=0, le=MAX_PICK_SKIP),
    user: User = Depends(verified_user),
    db: Session = Depends(get_db),
) -> PicksResponse:
    return picks.todays_picks(user, day, skip, db)


@picks_router.get("/picks/past")
def past_picks(
    user: User = Depends(verified_user), db: Session = Depends(get_db)
) -> PastPicksResponse:
    return picks.past_picks(user, db)


@picks_router.get("/picks/settings")
def pick_settings(
    user: User = Depends(verified_user), db: Session = Depends(get_db)
) -> PicksSettings:
    return picks.settings(user, db)


@picks_router.put("/picks/settings")
def update_pick_settings(
    body: PicksSettings, user: User = Depends(verified_user), db: Session = Depends(get_db)
) -> PicksSettings:
    return picks.update_settings(user, body, db)


@picks_router.delete("/picks/likes", status_code=NO_CONTENT)
def forget_pick_likes(
    user: User = Depends(verified_user), db: Session = Depends(get_db)
) -> Response:
    picks.forget_likes(user, db)
    return Response(status_code=NO_CONTENT)


@picks_router.post("/picks/{item_id}/like")
def like_pick(
    item_id: Annotated[str, Path(pattern=ITEM_ID)],
    user: User = Depends(verified_user),
    db: Session = Depends(get_db),
) -> PickOut:
    return picks.set_like(user, item_id, True, db)


@picks_router.delete("/picks/{item_id}/like")
def unlike_pick(
    item_id: Annotated[str, Path(pattern=ITEM_ID)],
    user: User = Depends(verified_user),
    db: Session = Depends(get_db),
) -> PickOut:
    return picks.set_like(user, item_id, False, db)


@picks_router.get("/other-side")
def other_side_post(
    user: User = Depends(verified_user), db: Session = Depends(get_db)
) -> OtherSideResponse:
    return OtherSideResponse(post=other_side.todays_post(user, db))


@picks_router.get("/other-side/why")
def other_side_why(_: User = Depends(verified_user)) -> WhyResponse:
    return WhyResponse(text=other_side.WHY)


@picks_router.post("/other-side/fewer", status_code=NO_CONTENT)
def other_side_fewer(
    user: User = Depends(verified_user), db: Session = Depends(get_db)
) -> Response:
    other_side.fewer(user, db)
    return Response(status_code=NO_CONTENT)
