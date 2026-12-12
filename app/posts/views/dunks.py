"""Dunk mode: turn it on or off, fetch ratio moments to play, mark them shown."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth.models import User
from app.common.db import get_db
from app.common.deps import required_user

from ..ratio import mark_dunks_seen, pending_dunks
from ..schema import DunkModeSetting, DunksResponse, DunksSeenRequest

router = APIRouter()


@router.get("/dunk-mode")
def get_dunk_mode(user: User = Depends(required_user)) -> DunkModeSetting:
    return DunkModeSetting(enabled=bool(user.dunk_mode))


@router.put("/dunk-mode")
def set_dunk_mode(
    body: DunkModeSetting, user: User = Depends(required_user), db: Session = Depends(get_db)
) -> DunkModeSetting:
    user.dunk_mode = body.enabled  # type: ignore[assignment]
    db.commit()
    return body


@router.get("/dunks")
def get_dunks(user: User = Depends(required_user), db: Session = Depends(get_db)) -> DunksResponse:
    """Ratio moments not shown yet (always none with Dunk mode off)."""
    return DunksResponse.model_validate({"dunks": pending_dunks(user, db)})


@router.post("/dunks/seen")
def dunks_seen(
    body: DunksSeenRequest, user: User = Depends(required_user), db: Session = Depends(get_db)
) -> DunksResponse:
    mark_dunks_seen(user, body.keys, db)
    return DunksResponse.model_validate({"dunks": pending_dunks(user, db)})
