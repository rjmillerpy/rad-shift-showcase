"""Remember this?: saved posts that come back as one quiet question a day."""

import time

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.auth.models import User
from app.posts.lookup import published_post_or_404
from app.posts.models import PostSave
from app.posts.toggles import toggle_save

from .constants import (
    CARD_NOT_FOUND,
    FIRST_DUE_SECONDS,
    SHOWN_FOR_SECONDS,
    RecallResult,
)
from .excerpts import excerpt, live_posts
from .models import RecallAnswer, RecallCard
from .schema import TodayCard
from .settings import settings_for
from .spacing import Schedule, due_after, next_schedule

COUNTED = {RecallResult.GOT_IT, RecallResult.NOT_YET}


def make_card(user: User, post_id: int, question: str | None, db: Session) -> RecallCard:
    """Save the post (if it isn't already) and bring it back as a question.
    Again for the same post: just changes the question."""
    published_post_or_404(post_id, db)
    if db.query(PostSave).filter_by(user_id=int(user.id), post_id=post_id).first() is None:
        toggle_save(post_id, user, db)
    card = db.query(RecallCard).filter_by(user_id=int(user.id), post_id=post_id).first()
    if card is None:
        now = int(time.time())
        card = RecallCard(user_id=int(user.id), post_id=post_id, created_at=now)
        card.due_at = now + FIRST_DUE_SECONDS
        db.add(card)
    card.question = question
    db.commit()
    return card


def drop_card(user: User, post_id: int, db: Session) -> None:
    """It stops coming back. The save stays."""
    db.query(RecallCard).filter_by(user_id=int(user.id), post_id=post_id).delete()
    db.commit()


def _todays_card(user_id: int, now: int, db: Session) -> RecallCard | None:
    """The card already shown in the last SHOWN_FOR_SECONDS, if any."""
    return (
        db.query(RecallCard)
        .filter(RecallCard.user_id == user_id, RecallCard.shown_at > now - SHOWN_FOR_SECONDS)
        .order_by(RecallCard.shown_at.desc())
        .first()
    )


def _next_due(user_id: int, now: int, db: Session) -> RecallCard | None:
    return (
        db.query(RecallCard)
        .filter(RecallCard.user_id == user_id, RecallCard.due_at <= now)
        .order_by(RecallCard.due_at)
        .first()
    )


def _today_view(card: RecallCard, db: Session) -> TodayCard | None:
    found = live_posts({card.post_id}, db).get(card.post_id)
    if found is None:
        return None
    post, username = found
    save = db.query(PostSave).filter_by(user_id=card.user_id, post_id=card.post_id).first()
    saved_at = (save.created_at if save else None) or card.created_at
    return TodayCard(
        id=card.id,
        post_id=post.id,
        question=card.question,
        excerpt=excerpt(str(post.text)),
        author_username=username,
        saved_at=saved_at,
    )


def today(user: User, db: Session) -> TodayCard | None:
    """At most one card a day: the day's card until it's answered, then
    nothing until SHOWN_FOR_SECONDS after it was first shown."""
    if not settings_for(int(user.id), db).recall_on:
        return None
    now = int(time.time())
    shown = _todays_card(int(user.id), now, db)
    if shown is not None:
        answered = shown.answered_at is not None and shown.answered_at >= (shown.shown_at or 0)
        return None if answered else _today_view(shown, db)
    card = _next_due(int(user.id), now, db)
    if card is None:
        return None
    card.shown_at = now
    db.commit()
    return _today_view(card, db)


def answer(user: User, card_id: int, result: RecallResult, db: Session) -> int:
    """Record the answer and reschedule. Returns when it comes back."""
    card = db.query(RecallCard).filter_by(id=card_id, user_id=int(user.id)).first()
    if card is None:
        raise HTTPException(status_code=404, detail=CARD_NOT_FOUND)
    now = int(time.time())
    current = Schedule(card.interval_days or 0.0, card.ease, card.got_it_count or 0)
    schedule = next_schedule(current, result)
    card.interval_days = schedule.interval_days
    card.ease = schedule.ease
    card.got_it_count = schedule.got_it_count
    card.due_at = due_after(now, schedule)
    card.answered_at = now
    if result in COUNTED and settings_for(int(user.id), db).record_activity:
        db.add(RecallAnswer(user_id=int(user.id), post_id=card.post_id, result=result, at=now))
    db.commit()
    return card.due_at
