"""Short, readable cuts of a post's text, and the posts behind them."""

from sqlalchemy.orm import Session

from app.auth.models import User
from app.posts.models import PostModel
from app.posts.serializer import by_active_authors

from .constants import EXCERPT_CHARS

ELLIPSIS = "…"


def excerpt(text: str, limit: int = EXCERPT_CHARS) -> str:
    """The text, or its first `limit` characters cut at a word, with an ellipsis."""
    text = text.strip()
    if len(text) <= limit:
        return text
    prefix = text[: limit + 1]
    space = prefix.rfind(" ")
    cut = prefix[:space] if space > 0 else text[:limit]
    return cut.rstrip() + ELLIPSIS


def live_posts(post_ids: set[int], db: Session) -> dict[int, tuple[PostModel, str]]:
    """The published posts among post_ids by active authors, with each author's
    username (two queries, however many posts)."""
    if not post_ids:
        return {}
    posts = (
        by_active_authors(db.query(PostModel))
        .filter(PostModel.id.in_(post_ids), PostModel.is_draft.is_(False))
        .all()
    )
    author_ids = {int(post.user_id) for post in posts}
    usernames = dict(db.query(User.id, User.username).filter(User.id.in_(author_ids)).all())
    return {int(post.id): (post, str(usernames[post.user_id])) for post in posts}
