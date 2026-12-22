"""Reactions that say something, and save for later (Thinking-first, Phase 1)."""

import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.models import User
from app.common.db import get_db
from app.common.deps import optional_user, required_user, verified_user
from app.common.schema import FrozenModel

from ..feeds import get_saved_posts_formatted
from ..models import PostModel, PostSave
from ..reactions import MAX_NOTE_LENGTH, ReactionKind, listing, react, take_back
from ..schema import SavedPostsResponse
from ..serializer import build_post_responses

router = APIRouter()

# How long "save for later" waits before the post comes back.
LATER_SECONDS = 3 * 24 * 60 * 60


class ReactionRequest(BaseModel):
    kind: ReactionKind
    note: str | None = Field(default=None, max_length=MAX_NOTE_LENGTH)


class ReactionResponse(FrozenModel):
    reactions: dict[str, int]
    mine: ReactionKind | None


class ReactionEntry(FrozenModel):
    username: str
    kind: ReactionKind
    note: str | None
    created_at: int


class ReactionListResponse(FrozenModel):
    reactions: list[ReactionEntry]


class LaterResponse(FrozenModel):
    saved: bool
    later: bool
    return_after: int | None


@router.put("/react/{post_id}")
def put_reaction(
    post_id: int,
    body: ReactionRequest,
    user: User = Depends(verified_user),
    db: Session = Depends(get_db),
) -> ReactionResponse:
    return ReactionResponse.model_validate(react(post_id, body.kind, body.note, user, db))


@router.delete("/react/{post_id}")
def delete_reaction(
    post_id: int,
    user: User = Depends(verified_user),
    db: Session = Depends(get_db),
) -> ReactionResponse:
    return ReactionResponse.model_validate(take_back(post_id, user, db))


@router.get("/{post_id}/reactions")
def get_reactions(
    post_id: int,
    viewer: User | None = Depends(optional_user),
    db: Session = Depends(get_db),
) -> ReactionListResponse:
    return ReactionListResponse.model_validate({"reactions": listing(post_id, viewer, db)})


def _live_post(post_id: int, db: Session) -> PostModel:
    post = db.query(PostModel).filter(PostModel.id == post_id).first()
    if post is None or post.is_draft:
        raise HTTPException(status_code=404, detail="Post not found")
    return post


@router.put("/save/{post_id}/later")
def save_for_later(
    post_id: int,
    user: User = Depends(verified_user),
    db: Session = Depends(get_db),
) -> LaterResponse:
    """Save the post (if it isn't already) and bring it back on a later visit."""
    from ..toggles import toggle_save

    _live_post(post_id, db)
    save = db.query(PostSave).filter_by(user_id=user.id, post_id=post_id).first()
    if save is None:
        toggle_save(post_id, user, db)
        save = db.query(PostSave).filter_by(user_id=user.id, post_id=post_id).one()
    save.later = True
    save.return_after = int(time.time()) + LATER_SECONDS
    save.returned_at = None
    db.commit()
    return LaterResponse(saved=True, later=True, return_after=save.return_after)


@router.delete("/save/{post_id}/later")
def keep_in_saved_only(
    post_id: int,
    user: User = Depends(verified_user),
    db: Session = Depends(get_db),
) -> LaterResponse:
    """It stays saved, and no longer comes back by itself."""
    save = db.query(PostSave).filter_by(user_id=user.id, post_id=post_id).first()
    if save is None:
        return LaterResponse(saved=False, later=False, return_after=None)
    save.later = False
    save.return_after = None
    db.commit()
    return LaterResponse(saved=True, later=False, return_after=None)


@router.get("/saved/later")
def saved_for_later(
    user: User = Depends(required_user),
    db: Session = Depends(get_db),
) -> SavedPostsResponse:
    """The "for later" tab of Saved."""
    return SavedPostsResponse(posts=get_saved_posts_formatted(user, db, later_only=True))


@router.post("/saved/back")
def back_now(
    user: User = Depends(required_user),
    db: Session = Depends(get_db),
) -> SavedPostsResponse:
    """Posts saved for later whose time has come: each is returned once (the
    feed shows it at the top of the visit), then stays in Saved as usual."""
    now = int(time.time())
    due = (
        db.query(PostSave)
        .filter(
            PostSave.user_id == user.id,
            PostSave.later.is_(True),
            PostSave.returned_at.is_(None),
            PostSave.return_after <= now,
        )
        .order_by(PostSave.return_after)
        .limit(1)
        .all()
    )
    if not due:
        return SavedPostsResponse(posts=[])
    for save in due:
        save.returned_at = now
        save.later = False
    db.commit()
    posts = db.query(PostModel).filter(PostModel.id.in_([s.post_id for s in due])).all()
    return SavedPostsResponse(posts=build_post_responses(posts, user, db, saved_override=True))
