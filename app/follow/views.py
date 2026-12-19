"""Follow / unfollow API endpoints."""

import logging

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy.orm import Session

from app.auth.constants import MAX_USERNAME_LEN
from app.auth.models import User
from app.auth.sessions import require_token
from app.blocks.service import is_blocked
from app.common.auth_jwt import AuthJWT
from app.common.db import get_db
from app.common.deps import required_user
from app.common.schema import MessageResponse
from app.common.utils import get_user, require_active, require_verified
from app.follow.schema import FollowingResponse
from app.follow.service import follow_user, is_following, list_followed, unfollow_user

logger = logging.getLogger(__name__)


follow_router = APIRouter()


UsernamePath = Path(..., min_length=1, max_length=MAX_USERNAME_LEN)


def _resolve_follow_target(
    username: str,
    Authorize: AuthJWT,
    db: Session,
) -> tuple[User, User]:
    """Resolve (current_user, target_user) and enforce shared preconditions.

    Raises 401 if unauthenticated, 403 if unverified, 404 if the target is gone.
    """
    require_token(Authorize, db)
    current = get_user(Authorize.get_jwt_subject(), db)
    if current is None:
        raise HTTPException(status_code=404, detail="User not found")
    require_active(current)
    require_verified(current)
    target = get_user(username, db)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    return current, target


@follow_router.get("/me/following")
def my_following(
    q: str = Query("", max_length=MAX_USERNAME_LEN, description="Start of a username"),
    user: User = Depends(required_user),
    db: Session = Depends(get_db),
) -> FollowingResponse:
    """People you follow, A to Z, for pickers such as Top Friends."""
    users, has_more = list_followed(user, q, db)
    return FollowingResponse.model_validate({"users": users, "has_more": has_more})


@follow_router.post("/{username}")
def follow(
    username: str = UsernamePath,
    Authorize: AuthJWT = Depends(),
    db: Session = Depends(get_db),
) -> MessageResponse:
    current, target = _resolve_follow_target(username, Authorize, db)
    if target.id == current.id:
        raise HTTPException(status_code=400, detail="You cannot follow yourself")
    if is_following(current.id, target.id, db):
        raise HTTPException(status_code=400, detail="Already following this user")
    if is_blocked(int(current.id), int(target.id), db):
        raise HTTPException(status_code=403, detail="You can't follow this account")
    follow_user(current, target, db)
    logger.info("User %s followed %s", current.id, target.id)
    return MessageResponse(message=f"You are now following {username}")


@follow_router.post("/un/{username}")
def unfollow(
    username: str = UsernamePath,
    Authorize: AuthJWT = Depends(),
    db: Session = Depends(get_db),
) -> MessageResponse:
    current, target = _resolve_follow_target(username, Authorize, db)
    if not is_following(current.id, target.id, db):
        raise HTTPException(status_code=400, detail="You are not following this user")
    unfollow_user(current, target, db)
    logger.info("User %s unfollowed %s", current.id, target.id)
    return MessageResponse(message=f"You have unfollowed {username}")
