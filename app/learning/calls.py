"""Your calls: predictions you make, that come back when they're due so you
can say how it went."""

import time

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.auth.models import User
from app.posts.lookup import published_post_or_404

from .constants import (
    ASK_LATER_SECONDS,
    CALL_NOT_FOUND,
    DUE_OUT_OF_RANGE,
    MAX_CALL_HORIZON_SECONDS,
    MAX_OPEN_CALLS,
    SETTLED_SHOWN,
    TOO_MANY_CALLS,
    Outcome,
)
from .excerpts import excerpt, live_posts
from .models import Call
from .schema import CallRequest, CallResponse, CallsResponse


def call_views(calls: list[Call], db: Session) -> list[CallResponse]:
    """The calls as responses, with their posts' excerpts in one query."""
    posts = live_posts({call.post_id for call in calls if call.post_id}, db)
    return [
        CallResponse(
            id=call.id,
            text=call.text,
            confidence=call.confidence,
            post_id=call.post_id,
            post_excerpt=excerpt(str(posts[call.post_id][0].text))
            if call.post_id in posts
            else None,
            created_at=call.created_at,
            due_at=call.due_at,
            settled_at=call.settled_at,
            outcome=call.outcome,
            note=call.note,
        )
        for call in calls
    ]


def _open(user_id: int, db: Session):  # noqa: ANN202 (a Query)
    return db.query(Call).filter(Call.user_id == user_id, Call.settled_at.is_(None))


def make_call(user: User, body: CallRequest, db: Session) -> Call:
    now = int(time.time())
    if not now < body.due_at <= now + MAX_CALL_HORIZON_SECONDS:
        raise HTTPException(status_code=400, detail=DUE_OUT_OF_RANGE)
    if body.post_id is not None:
        published_post_or_404(body.post_id, db)
    if _open(int(user.id), db).count() >= MAX_OPEN_CALLS:
        raise HTTPException(status_code=400, detail=TOO_MANY_CALLS)
    call = Call(
        user_id=int(user.id),
        post_id=body.post_id,
        text=body.text.strip(),
        confidence=body.confidence,
        created_at=now,
        due_at=body.due_at,
    )
    db.add(call)
    db.commit()
    return call


def my_calls(user: User, db: Session) -> CallsResponse:
    now = int(time.time())
    unsettled = _open(int(user.id), db).order_by(Call.due_at).limit(MAX_OPEN_CALLS).all()
    settled = (
        db.query(Call)
        .filter(Call.user_id == int(user.id), Call.settled_at.is_not(None))
        .order_by(Call.settled_at.desc())
        .limit(SETTLED_SHOWN)
        .all()
    )
    views = call_views([*unsettled, *settled], db)
    due_count = sum(1 for call in unsettled if call.due_at <= now)
    open_count = len(unsettled)
    return CallsResponse(
        due=views[:due_count], open=views[due_count:open_count], settled=views[open_count:]
    )


def _mine(user: User, call_id: int, db: Session) -> Call:
    call = db.query(Call).filter_by(id=call_id, user_id=int(user.id)).first()
    if call is None:
        raise HTTPException(status_code=404, detail=CALL_NOT_FOUND)
    return call


def settle(user: User, call_id: int, outcome: Outcome, note: str | None, db: Session) -> Call:
    """Say how it went, or "ask me later" (Outcome.LATER) for another week."""
    call = _mine(user, call_id, db)
    now = int(time.time())
    if outcome is Outcome.LATER:
        call.due_at = max(now, call.due_at) + ASK_LATER_SECONDS
    else:
        call.settled_at = now
        call.outcome = outcome
        call.note = note
    db.commit()
    return call


def delete_call(user: User, call_id: int, db: Session) -> None:
    db.delete(_mine(user, call_id, db))
    db.commit()
