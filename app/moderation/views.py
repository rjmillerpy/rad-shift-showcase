"""The rules, your standing, appeals and the transparency report: /moderation."""

import time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.admin import chain
from app.auth.models import User
from app.auth.sessions import require_token
from app.common.auth_jwt import AuthJWT
from app.common.db import get_db
from app.common.schema import StatusResponse
from app.common.utils import get_user

from .decisions import appeal, my_decisions
from .rules import PRINCIPLE, SITE_RULES
from .schema import (
    AppealIn,
    LogCodeResponse,
    SiteRulesResponse,
    StandingResponse,
    TransparencyResponse,
)
from .transparency import report

moderation_router = APIRouter()


def signed_in_user(Authorize: AuthJWT = Depends(), db: Session = Depends(get_db)) -> User:
    """Whoever is signed in, banned and suspended people included: this is where
    they find out why, and appeal."""
    require_token(Authorize, db)
    user = get_user(Authorize.get_jwt_subject(), db)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@moderation_router.get("/rules")
def rules() -> SiteRulesResponse:
    found = [{"key": r.key, "title": r.title, "text": r.text} for r in SITE_RULES]
    return SiteRulesResponse.model_validate({"principle": PRINCIPLE, "rules": found})


@moderation_router.get("/transparency")
def transparency(db: Session = Depends(get_db)) -> TransparencyResponse:
    return TransparencyResponse.model_validate(report(db))


@moderation_router.get("/transparency/record/{number}")
def log_code(number: int, db: Session = Depends(get_db)) -> LogCodeResponse:
    """Check a code noted earlier: the log's code as it stood after that many records."""
    code = chain.code_at(db, number)
    if code is None:
        raise HTTPException(status_code=404, detail="There's no record with that number yet.")
    return LogCodeResponse(number=number, code=code)


@moderation_router.get("/mine")
def mine(user: User = Depends(signed_in_user), db: Session = Depends(get_db)) -> StandingResponse:
    until = user.suspended_until
    return StandingResponse.model_validate(
        {
            "banned": user.is_banned,
            "suspended_until": until if until and until > time.time() else None,
            "decisions": my_decisions(user, db),
        }
    )


@moderation_router.post("/decisions/{action_id}/appeal")
def post_appeal(
    action_id: int,
    body: AppealIn,
    user: User = Depends(signed_in_user),
    db: Session = Depends(get_db),
) -> StatusResponse:
    appeal(user, action_id, body.text, db)
    return StatusResponse(status="pending")
