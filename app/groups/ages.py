"""Under-18s and adults don't share group chats (the owner's rule, 2026-12-26).

One exception: someone who joined a chat while under 18 may stay in it beside
under-18s until they turn 20. Anyone whose age we don't know counts as an adult.
"""

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.auth.age import ADULT_AGE, age_on, today
from app.auth.models import User

from .access import active_members
from .constants import TEEN_GRACE_AGE
from .models import GroupMember


def is_minor(user: User) -> bool:
    born = user.birthdate
    return born is not None and age_on(born, today()) < ADULT_AGE  # type: ignore[arg-type]


def joined_young(user: User, joined_at: int | None) -> bool:
    born = user.birthdate
    if born is None or joined_at is None:
        return False
    joined_on = datetime.fromtimestamp(joined_at, UTC).date()
    return age_on(born, joined_on) < ADULT_AGE  # type: ignore[arg-type]


def may_stay_with_minors(user: User, joined_at: int | None) -> bool:
    """A minor, or an adult who joined while a minor and isn't yet 20."""
    born = user.birthdate
    if born is None:
        return False
    age_now = age_on(born, today())  # type: ignore[arg-type]
    if age_now < ADULT_AGE:
        return True
    return age_now < TEEN_GRACE_AGE and joined_young(user, joined_at)


def members_with_users(chat_id: int, db: Session) -> list[tuple[GroupMember, User]]:
    members = active_members(chat_id, db)
    users = {int(u.id): u for u in db.query(User).filter(User.id.in_([m.user_id for m in members]))}
    return [(m, users[m.user_id]) for m in members if m.user_id in users]


def ages_clash(newcomer: User, chat_id: int, db: Session, joined_at: int | None = None) -> bool:
    """Would joining put an under-18 beside an adult? Someone new joins today, so an adult
    has the grace of having joined young only when coming back to a revived chat
    (joined_at: when they first joined it)."""
    others = [(m, u) for m, u in members_with_users(chat_id, db) if u.id != newcomer.id]
    if is_minor(newcomer):
        return any(not may_stay_with_minors(u, m.joined_at) for m, u in others)
    if may_stay_with_minors(newcomer, joined_at):
        return False
    return any(is_minor(u) for _, u in others)


def has_minor(chat_id: int, db: Session) -> bool:
    """For anything a chat with under-18s must not show or play."""
    return any(is_minor(u) for _, u in members_with_users(chat_id, db))
