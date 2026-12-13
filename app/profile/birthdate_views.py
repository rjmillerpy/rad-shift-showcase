"""Your birthdate: set once (it gates 18+ features), then shown only to you as a range.

Included in profile_router (views.py) under /profile; both paths have two
segments, so the /{username} catch-all never takes them.
"""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.auth.age import age_range, birthdate_problem, is_adult
from app.auth.models import User
from app.common.db import get_db
from app.common.deps import required_user
from app.common.schema import FrozenModel

birthdate_router = APIRouter()
ALREADY_SET = "Your birthdate is already set. Contact support if it's wrong."


class BirthdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    birthdate: date


class BirthdateOut(FrozenModel):
    is_set: bool
    age_range: str | None = None
    is_adult: bool = False


def _out(user: User) -> BirthdateOut:
    born = user.birthdate if isinstance(user.birthdate, date) else None
    return BirthdateOut(is_set=born is not None, age_range=age_range(born), is_adult=is_adult(born))


@birthdate_router.get("/me/birthdate")
def get_birthdate(user: User = Depends(required_user)) -> BirthdateOut:
    return _out(user)


@birthdate_router.put("/me/birthdate")
def set_birthdate(
    body: BirthdateIn, user: User = Depends(required_user), db: Session = Depends(get_db)
) -> BirthdateOut:
    if user.birthdate is not None:
        raise HTTPException(status_code=409, detail=ALREADY_SET)
    problem = birthdate_problem(body.birthdate)
    if problem:
        raise HTTPException(status_code=400, detail=problem)
    user.birthdate = body.birthdate
    db.commit()
    return _out(user)
