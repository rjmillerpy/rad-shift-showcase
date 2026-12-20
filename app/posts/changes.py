"""An author changing or deleting their own post."""

import logging
import time

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.auth.models import User

from .models import PostEdit, PostModel, PostTopic
from .serializer import by_active_authors
from .topics import save_topics

logger = logging.getLogger(__name__)

MAX_EDITS = 50  # per post: every earlier text is kept


def _own_post(post_id: int, user: User, db: Session) -> PostModel:
    """Someone else's post gets the same answer as a missing one."""
    post = db.query(PostModel).filter(PostModel.id == post_id, PostModel.user_id == user.id).first()
    if post is None:
        raise HTTPException(status_code=404, detail="Post not found")
    return post


def edit_post(post_id: int, text: str, user: User, db: Session) -> PostModel:
    """Change a post's text. Once published, the earlier text stays readable, so
    nobody who liked or quoted the post can be made to have agreed to another."""
    post = _own_post(post_id, user, db)
    text = text.strip()
    has_attachment = any(
        (
            post.image_url,
            post.image_urls,
            post.video_url,
            post.audio_url,
            post.document_urls,
            post.widget_id,
        )
    )
    if not text and not has_attachment:
        raise HTTPException(status_code=400, detail="Write something, or delete the post")
    if text == post.text:
        return post
    if not post.is_draft:
        if db.query(PostEdit).filter(PostEdit.post_id == post_id).count() >= MAX_EDITS:
            raise HTTPException(
                status_code=400, detail=f"A post can be edited {MAX_EDITS} times at most"
            )
        now = int(time.time())
        db.add(PostEdit(post_id=post_id, text=str(post.text), replaced_at=now))
        post.edited_at = now  # type: ignore[assignment]
    post.text = text  # type: ignore[assignment]
    db.query(PostTopic).filter(PostTopic.post_id == post_id).delete(synchronize_session=False)
    save_topics(post, db)
    db.commit()
    return post


def earlier_versions(post_id: int, db: Session) -> list[PostEdit]:
    """What a published post used to say, newest first."""
    post = (
        by_active_authors(db.query(PostModel))
        .filter(PostModel.id == post_id, PostModel.is_draft.is_(False))
        .first()
    )
    if post is None:
        raise HTTPException(status_code=404, detail="Post not found")
    return db.query(PostEdit).filter(PostEdit.post_id == post_id).order_by(PostEdit.id.desc()).all()


def delete_post(post_id: int, user: User, db: Session) -> None:
    """Hide a post everywhere at once; it is erased later (purge.py)."""
    post = _own_post(post_id, user, db)
    post.deleted_at = int(time.time())  # type: ignore[assignment]
    db.commit()
    logger.info("Post %s deleted by its author", post_id)
