"""Dunk mode: turn it on or off, fetch ratio moments to play, mark them shown.

Also where the home feed reports which posts it showed (app/posts/candidates.py).
"""

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.auth.models import User
from app.common.db import get_db
from app.common.deps import required_user

from ..candidates import record_seen
from ..ratio import mark_dunks_seen, pending_dunks
from ..schema import DunkModeSetting, DunksResponse, DunksSeenRequest, SeenRequest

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


@router.post("/seen", status_code=204)
def posts_seen(
    body: SeenRequest, user: User = Depends(required_user), db: Session = Depends(get_db)
) -> Response:
    """Posts the home feed showed: old popular ones won't be offered to this reader again."""
    record_seen(user, body.post_ids, db)
    return Response(status_code=204)
