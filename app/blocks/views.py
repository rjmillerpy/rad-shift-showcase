"""Block and unblock people; see who you've blocked. Served under /blocks."""

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy.orm import Session

from app.auth.models import User
from app.common.db import get_db
from app.common.deps import required_user
from app.common.schema import FrozenModel
from app.common.utils import get_user
from app.profile.constants import MAX_USERNAME_PATH_LEN

from .service import MAX_BLOCKS, block, block_count, my_blocks, unblock

blocks_router = APIRouter()


class BlockedUser(FrozenModel):
    username: str
    blocked_at: int


class BlocksResponse(FrozenModel):
    blocks: list[BlockedUser]


class BlockStatus(FrozenModel):
    status: str  # "blocked", "already_blocked", "unblocked", "not_blocked"


def _target(username: str, me: User, db: Session) -> User:
    target = get_user(username, db)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    if target.id == me.id:
        raise HTTPException(status_code=400, detail="You can't block yourself")
    return target


@blocks_router.get("")
def list_blocks(
    user: User = Depends(required_user), db: Session = Depends(get_db)
) -> BlocksResponse:
    return BlocksResponse.model_validate({"blocks": my_blocks(user, db)})


@blocks_router.post("/{username}")
def block_user(
    username: str = Path(..., max_length=MAX_USERNAME_PATH_LEN),
    user: User = Depends(required_user),
    db: Session = Depends(get_db),
) -> BlockStatus:
    target = _target(username, user, db)
    if block_count(user, db) >= MAX_BLOCKS:
        raise HTTPException(status_code=400, detail=f"You can block up to {MAX_BLOCKS} people")
    return BlockStatus(status="blocked" if block(user, target, db) else "already_blocked")


@blocks_router.delete("/{username}")
def unblock_user(
    username: str = Path(..., max_length=MAX_USERNAME_PATH_LEN),
    user: User = Depends(required_user),
    db: Session = Depends(get_db),
) -> BlockStatus:
    target = _target(username, user, db)
    return BlockStatus(status="unblocked" if unblock(user, target, db) else "not_blocked")
