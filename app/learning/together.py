"""What this month and the board share: names, time, and "not here" errors."""

import calendar
import time
from collections.abc import Iterable
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.auth.models import User
from app.groups.access import my_chat
from app.groups.constants import RANK, ROLE_ADMIN
from app.groups.models import GroupMember

from .constants import DAY, SOMEONE

WEEK = 7 * DAY


def now() -> int:
    return int(time.time())


def month_key(at: int) -> str:
    """ "YYYY-MM" in UTC."""
    return time.strftime("%Y-%m", time.gmtime(at))


def month_start(at: int) -> int:
    """00:00 UTC on the 1st of at's month."""
    t = time.gmtime(at)
    return calendar.timegm((t.tm_year, t.tm_mon, 1, 0, 0, 0))


def week_of(at: int) -> int:
    """The Monday (00:00 UTC) of at's week. 1970-01-01 was a Thursday."""
    day = at // DAY
    return (day - (day + 3) % 7) * DAY


def membership(me: User, chat_id: int, db: Session) -> GroupMember:
    """My active membership of the chat; 404 (or the ban notice) if I'm not in it."""
    return my_chat(me, chat_id, db)[1]


def is_admin(member: GroupMember) -> bool:
    return RANK[member.role] >= RANK[ROLE_ADMIN]


def names(user_ids: Iterable[int | None], db: Session) -> dict[int | None, str]:
    """Usernames by id; a gone account (None or missing) reads "someone"."""
    ids = {i for i in user_ids if i is not None}
    if not ids:
        return {}
    rows: list[Any] = db.query(User.id, User.username).filter(User.id.in_(ids)).all()
    return {int(uid): str(name) for uid, name in rows}


def name_of(found: dict[int | None, str], user_id: int | None) -> str:
    return found.get(user_id, SOMEONE)


def missing(what: str) -> HTTPException:
    return HTTPException(status_code=404, detail=f"{what} not found")
