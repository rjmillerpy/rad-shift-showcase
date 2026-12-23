"""This month: a group's thing for the month, its weekly bits, and what's next.

Members suggest and vote; on the first read in a new month (UTC) the
most-voted suggestion made before that month began, with at least one vote,
becomes the month's thing (ties: the earliest). A suggestion made mid-month
waits for the next one, or for someone to start it. With nothing going on, anyone can start one. Joining only puts
the month on your list: nobody sees who joined or how far anyone got.
"""

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.models import User

from .constants import EARLIER_MONTHS_SHOWN, MAX_OPEN_SUGGESTIONS
from .group_models import GroupMonth, MonthBit, MonthJoin, MonthSuggestion, SuggestionVote
from .group_schema import (
    BitOut,
    BitRequest,
    CurrentOut,
    EarlierMonth,
    MonthResponse,
    SuggestionOut,
    SuggestionRequest,
)
from .together import (
    is_admin,
    membership,
    missing,
    month_key,
    month_start,
    name_of,
    names,
    now,
    week_of,
)


def month_view(me: User, chat_id: int, db: Session) -> MonthResponse:
    membership(me, chat_id, db)
    current = _current(chat_id, db)
    earlier = (
        db.query(GroupMonth)
        .filter(GroupMonth.chat_id == chat_id, GroupMonth.month < month_key(now()))
        .order_by(GroupMonth.month.desc())
        .limit(EARLIER_MONTHS_SHOWN)
        .all()
    )
    return MonthResponse(
        current=_current_out(current, int(me.id), db) if current else None,
        suggestions=_suggestions(chat_id, int(me.id), db),
        earlier=[EarlierMonth(title=m.title, month=m.month) for m in earlier],
    )


def suggest(me: User, chat_id: int, body: SuggestionRequest, db: Session) -> SuggestionOut:
    membership(me, chat_id, db)
    open_mine = (
        db.query(MonthSuggestion)
        .filter(
            MonthSuggestion.chat_id == chat_id,
            MonthSuggestion.suggested_by == me.id,
            MonthSuggestion.used_at.is_(None),
        )
        .count()
    )
    if open_mine >= MAX_OPEN_SUGGESTIONS:
        raise HTTPException(
            status_code=409, detail=f"you've got {MAX_OPEN_SUGGESTIONS} ideas waiting already"
        )
    row = MonthSuggestion(
        chat_id=chat_id,
        title=body.title,
        blurb=body.blurb,
        suggested_by=int(me.id),
        created_at=now(),
    )
    db.add(row)
    db.commit()
    return _suggestion_out(row, int(me.id), db)


def vote(me: User, chat_id: int, suggestion_id: int, on: bool, db: Session) -> SuggestionOut:
    membership(me, chat_id, db)
    row = _open_suggestion(chat_id, suggestion_id, db)
    existing = (
        db.query(SuggestionVote)
        .filter(SuggestionVote.suggestion_id == row.id, SuggestionVote.user_id == me.id)
        .first()
    )
    if on and existing is None:
        db.add(SuggestionVote(suggestion_id=row.id, user_id=int(me.id)))
        try:
            db.commit()
        except IntegrityError:  # a double tap: the vote is already there
            db.rollback()
    elif not on and existing is not None:
        db.delete(existing)
        db.commit()
    return _suggestion_out(row, int(me.id), db)


def drop_suggestion(me: User, chat_id: int, suggestion_id: int, db: Session) -> None:
    member = membership(me, chat_id, db)
    row = _open_suggestion(chat_id, suggestion_id, db)
    if row.suggested_by != me.id and not is_admin(member):
        raise HTTPException(status_code=403, detail="only who suggested it, or an admin")
    db.delete(row)
    db.commit()


def start(me: User, chat_id: int, suggestion_id: int, db: Session) -> MonthResponse:
    membership(me, chat_id, db)
    if _current(chat_id, db) is not None:
        raise HTTPException(status_code=409, detail="there's already a thing this month")
    _begin(_open_suggestion(chat_id, suggestion_id, db), int(me.id), db)
    return month_view(me, chat_id, db)


def add_bit(me: User, chat_id: int, body: BitRequest, db: Session) -> BitOut:
    membership(me, chat_id, db)
    current = _current(chat_id, db)
    if current is None:
        raise HTTPException(status_code=409, detail="nothing on this month yet")
    at = now()
    bit = MonthBit(
        month_id=current.id,
        prompt=body.prompt,
        link_url=body.link_url,
        link_label=body.link_label,
        created_by=int(me.id),
        created_at=at,
        week_of=week_of(at),
    )
    db.add(bit)
    db.commit()
    return _bit_out(bit)


def set_joined(me: User, chat_id: int, joined: bool, db: Session) -> MonthResponse:
    membership(me, chat_id, db)
    current = _current(chat_id, db)
    if current is None:
        raise HTTPException(status_code=409, detail="nothing on this month yet")
    row = (
        db.query(MonthJoin)
        .filter(MonthJoin.month_id == current.id, MonthJoin.user_id == me.id)
        .first()
    )
    if joined and row is None:
        db.add(MonthJoin(month_id=current.id, user_id=int(me.id)))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
    elif not joined and row is not None:
        db.delete(row)
        db.commit()
    return month_view(me, chat_id, db)


# --- helpers ---


def _current(chat_id: int, db: Session) -> GroupMonth | None:
    """This month's thing, rolling the top suggestion over on the first read."""
    key = month_key(now())
    found = (
        db.query(GroupMonth).filter(GroupMonth.chat_id == chat_id, GroupMonth.month == key).first()
    )
    if found is not None:
        return found
    top = _top_suggestion(chat_id, db)
    if top is None:
        return None
    return _begin(top, None, db)


def _top_suggestion(chat_id: int, db: Session) -> MonthSuggestion | None:
    votes = func.count(SuggestionVote.id)
    row = (
        db.query(MonthSuggestion, votes)
        .join(SuggestionVote, SuggestionVote.suggestion_id == MonthSuggestion.id)
        .filter(
            MonthSuggestion.chat_id == chat_id,
            MonthSuggestion.used_at.is_(None),
            MonthSuggestion.created_at < month_start(now()),
        )
        .group_by(MonthSuggestion.id)
        .order_by(votes.desc(), MonthSuggestion.created_at, MonthSuggestion.id)
        .first()
    )
    return row[0] if row else None


def _begin(suggestion: MonthSuggestion, by: int | None, db: Session) -> GroupMonth | None:
    at = now()
    month = GroupMonth(
        chat_id=suggestion.chat_id,
        month=month_key(at),
        title=suggestion.title,
        blurb=suggestion.blurb,
        created_by=by if by is not None else suggestion.suggested_by,
        created_at=at,
    )
    suggestion.used_at = at
    db.add(month)
    try:
        db.commit()
    except IntegrityError:  # someone else started this month first
        db.rollback()
        return (
            db.query(GroupMonth)
            .filter(GroupMonth.chat_id == suggestion.chat_id, GroupMonth.month == month_key(at))
            .first()
        )
    return month


def _open_suggestion(chat_id: int, suggestion_id: int, db: Session) -> MonthSuggestion:
    row = db.get(MonthSuggestion, suggestion_id)
    if row is None or row.chat_id != chat_id or row.used_at is not None:
        raise missing("suggestion")
    return row


def _suggestions(chat_id: int, me_id: int, db: Session) -> list[SuggestionOut]:
    rows = (
        db.query(MonthSuggestion)
        .filter(MonthSuggestion.chat_id == chat_id, MonthSuggestion.used_at.is_(None))
        .all()
    )
    out = [_suggestion_out(r, me_id, db) for r in rows]
    order = {r.id: (r.created_at, r.id) for r in rows}
    return sorted(out, key=lambda s: (-s.votes, order[s.id]))


def _suggestion_out(row: MonthSuggestion, me_id: int, db: Session) -> SuggestionOut:
    voters = [
        v
        for (v,) in db.query(SuggestionVote.user_id).filter(SuggestionVote.suggestion_id == row.id)
    ]
    found = names([row.suggested_by], db)
    return SuggestionOut(
        id=int(row.id),
        title=row.title,
        blurb=row.blurb,
        by=name_of(found, row.suggested_by),
        votes=len(voters),
        voted=me_id in voters,
        mine=row.suggested_by == me_id,
    )


def _current_out(month: GroupMonth, me_id: int, db: Session) -> CurrentOut:
    bits = (
        db.query(MonthBit)
        .filter(MonthBit.month_id == month.id)
        .order_by(MonthBit.created_at.desc(), MonthBit.id.desc())
        .all()
    )
    this_monday = week_of(now())
    this_week = next((b for b in bits if b.week_of == this_monday), None)
    joined = (
        db.query(MonthJoin)
        .filter(MonthJoin.month_id == month.id, MonthJoin.user_id == me_id)
        .first()
        is not None
    )
    return CurrentOut(
        id=int(month.id),
        title=month.title,
        blurb=month.blurb,
        month=month.month,
        joined=joined,
        this_week=_bit_out(this_week) if this_week else None,
        earlier_bits=[_bit_out(b) for b in bits if b is not this_week],
    )


def _bit_out(bit: MonthBit) -> BitOut:
    return BitOut(
        id=int(bit.id),
        prompt=bit.prompt,
        link_url=bit.link_url,
        link_label=bit.link_label,
        created_at=bit.created_at,
        week_of=bit.week_of,
    )
