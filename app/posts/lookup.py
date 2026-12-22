"""Finding a published post by id, for features that act on one."""

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .models import PostModel
from .serializer import by_active_authors

POST_NOT_FOUND = "Post not found"


def published_post_or_404(post_id: int, db: Session) -> PostModel:
    """The post, if it's published and its author's account is active; else 404."""
    post = (
        by_active_authors(db.query(PostModel))
        .filter(PostModel.id == post_id, PostModel.is_draft.is_(False))
        .first()
    )
    if post is None:
        raise HTTPException(status_code=404, detail=POST_NOT_FOUND)
    return post
