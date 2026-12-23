"""Might be your thing: one puzzle and one story a day from picks_data.py.

With picks personal (the default) the day's choice leans toward the tags of
things the reader liked; otherwise everyone gets the same ones that day. The
choice is seeded by (reader, day), so it holds all day and "something else"
walks the same order. Liking is the only signal: how anyone did is never kept.
"""

import datetime as dt
import hashlib
import random
from collections import Counter

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.models import User

from .constants import LIKED_TAG_WEIGHT, MAX_PICK_SKIP, PAST_PICK_DAYS
from .picks_data import BY_KIND, CATALOGUE, TAG_PHRASES, Item
from .picks_models import PickLike, PickSettings, PickShown
from .picks_schema import PastPick, PastPicksResponse, PickOut, PicksResponse, PicksSettings
from .together import now


def todays_picks(me: User, day: str, skip: int, db: Session) -> PicksResponse:
    _check_day(day)
    personal = _personal(int(me.id), db)
    liked = _liked(int(me.id), db)
    tags = _liked_tags(liked) if personal else Counter()
    seed_who = str(me.id) if personal else "everyone"
    puzzle = _choose("puzzle", seed_who, day, tags, skip)
    story = _choose("story", seed_who, day, tags, skip)
    if skip == 0:
        _remember(int(me.id), day, puzzle, story, db)
    return PicksResponse(
        puzzle=_out(puzzle, liked, tags),
        story=_out(story, liked, tags),
        personal=personal,
    )


def past_picks(me: User, db: Session) -> PastPicksResponse:
    rows = (
        db.query(PickShown)
        .filter(PickShown.user_id == me.id)
        .order_by(PickShown.day.desc())
        .limit(PAST_PICK_DAYS)
        .all()
    )
    liked = _liked(int(me.id), db)
    picks = [
        PastPick(
            day=r.day,
            puzzle=_out(CATALOGUE[r.puzzle_id], liked, Counter()),
            story=_out(CATALOGUE[r.story_id], liked, Counter()),
        )
        for r in rows
        if r.puzzle_id in CATALOGUE and r.story_id in CATALOGUE
    ]
    return PastPicksResponse(picks=picks)


def set_like(me: User, item_id: str, on: bool, db: Session) -> PickOut:
    item = CATALOGUE.get(item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="pick not found")
    row = db.query(PickLike).filter(PickLike.user_id == me.id, PickLike.item_id == item_id).first()
    if on and row is None:
        db.add(PickLike(user_id=int(me.id), item_id=item_id, at=now()))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
    elif not on and row is not None:
        db.delete(row)
        db.commit()
    return _out(item, _liked(int(me.id), db), Counter())


def settings(me: User, db: Session) -> PicksSettings:
    return PicksSettings(personal=_personal(int(me.id), db))


def update_settings(me: User, body: PicksSettings, db: Session) -> PicksSettings:
    row = db.get(PickSettings, me.id)
    if row is None:
        row = PickSettings(user_id=int(me.id))
        db.add(row)
    row.personal = body.personal
    db.commit()
    return PicksSettings(personal=row.personal)


def forget_likes(me: User, db: Session) -> None:
    db.query(PickLike).filter(PickLike.user_id == me.id).delete(synchronize_session=False)
    db.commit()


# --- helpers ---


def _check_day(day: str) -> None:
    """The reader's own date, within a day of UTC's (every time zone fits)."""
    try:
        asked = dt.date.fromisoformat(day)
    except ValueError as err:
        raise HTTPException(status_code=422, detail="day is YYYY-MM-DD") from err
    today = dt.datetime.fromtimestamp(now(), dt.UTC).date()
    if abs((asked - today).days) > 1:
        raise HTTPException(status_code=422, detail="day is your today")


def _personal(user_id: int, db: Session) -> bool:
    row = db.get(PickSettings, user_id)
    return True if row is None else bool(row.personal)


def _liked(user_id: int, db: Session) -> set[str]:
    return {i for (i,) in db.query(PickLike.item_id).filter(PickLike.user_id == user_id)}


def _liked_tags(liked: set[str]) -> Counter:
    return Counter(tag for i in liked if i in CATALOGUE for tag in CATALOGUE[i].tags)


def _choose(kind: str, who: str, day: str, tags: Counter, skip: int) -> Item:
    """The skip-th item of a seeded order, weighted toward liked tags, without repeats."""
    seed = hashlib.sha256(f"{who}|{day}|{kind}".encode()).digest()
    rng = random.Random(seed)  # nosec B311 - a seeded daily pick, not security
    pool = list(BY_KIND[kind])
    order: list[Item] = []
    while pool and len(order) <= min(skip, MAX_PICK_SKIP):
        weights = [1 + LIKED_TAG_WEIGHT * sum(tags[t] > 0 for t in item.tags) for item in pool]
        order.append(pool.pop(rng.choices(range(len(pool)), weights=weights)[0]))
    return order[min(skip, len(order) - 1)]


def _remember(user_id: int, day: str, puzzle: Item, story: Item, db: Session) -> None:
    exists = db.query(PickShown).filter(PickShown.user_id == user_id, PickShown.day == day).first()
    if exists is not None:
        return
    db.add(PickShown(user_id=user_id, day=day, puzzle_id=puzzle.id, story_id=story.id))
    try:
        db.commit()
    except IntegrityError:  # two tabs at once
        db.rollback()


def _why(item: Item, tags: Counter) -> str | None:
    """Taste, never skill: the most-liked tag this item shares."""
    shared = [t for t in item.tags if tags[t] > 0 and t in TAG_PHRASES]
    if not shared:
        return None
    best = max(shared, key=lambda t: (tags[t], -item.tags.index(t)))
    return f"you liked {TAG_PHRASES[best]}."


def _out(item: Item, liked: set[str], tags: Counter) -> PickOut:
    return PickOut(
        id=item.id,
        kind=item.kind,
        title=item.title,
        teaser=item.teaser,
        body=item.body,
        hint=item.hint,
        answer=item.answer,
        art=item.art,
        liked=item.id in liked,
        why=_why(item, tags),
    )
