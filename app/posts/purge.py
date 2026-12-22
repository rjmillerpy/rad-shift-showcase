"""Erasing posts and blog posts some time after their authors deleted them.

They are hidden from the moment they are deleted, so nothing depends on this
running on time. The wait leaves moderators something to look at when a post
is deleted to escape a report; while such a report is open, it waits longer.
"""

import time
from typing import Any

from sqlalchemy import String, cast, exists, or_
from sqlalchemy.orm import Session

from app.admin.models import REPORT_STATUS_PENDING, Report
from app.blog.models import BlogPost, BlogView
from app.common.hidden_rows import INCLUDE_REMOVED
from app.common.s3 import delete_public_object

from .models import (
    PostLaugh,
    PostLike,
    PostModel,
    PostReaction,
    PostSave,
    PostSeen,
    PostShare,
    Repost,
    Slop,
)

KEEP_SECONDS = 30 * 24 * 60 * 60
BATCH = 200

# Rows that go with the post. The other tables that mention a post say what
# happens to them in their foreign key (ON DELETE CASCADE or SET NULL).
_GO_WITH_THE_POST: tuple[Any, ...] = (
    PostLike.post_id,
    Repost.original_post_id,
    PostShare.post_id,
    PostSave.post_id,
    PostLaugh.post_id,
    PostReaction.post_id,
    Slop.post_id,
    PostSeen.post_id,
)


def _expired(model: Any, reported: Any, db: Session) -> list[Any]:
    waiting = exists().where(reported == model.id, Report.status == REPORT_STATUS_PENDING)
    return (
        db.query(model)
        .filter(model.deleted_at < int(time.time()) - KEEP_SECONDS, ~waiting)
        .order_by(model.id)
        .limit(BATCH)
        .execution_options(**{INCLUDE_REMOVED: True})
        .all()
    )


def _files(post: PostModel) -> set[str]:
    """Every stored file of a post: its attachments, and each size of its pictures."""
    sizes: Any = post.image_variants or {}
    urls: list[Any] = [post.image_url, post.video_url, post.audio_url]
    urls += [*(post.image_urls or []), *(post.document_urls or []), *sizes]
    for each in sizes.values():
        urls += each.values()
    return {url for url in urls if url}


def _still_used(url: str, db: Session) -> bool:
    """Whether a post that stays shows the same file."""
    return (
        db.query(PostModel.id)
        .filter(
            or_(
                PostModel.image_url == url,
                PostModel.video_url == url,
                PostModel.audio_url == url,
                cast(PostModel.image_urls, String).contains(url),
                cast(PostModel.document_urls, String).contains(url),
            )
        )
        .execution_options(**{INCLUDE_REMOVED: True})
        .first()
        is not None
    )


def _erase(column: Any, ids: list[int], db: Session) -> None:
    db.query(column.class_).filter(column.in_(ids)).delete(synchronize_session=False)


def purge_posts(db: Session) -> int:
    posts = _expired(PostModel, Report.post_id, db)
    ids = [int(post.id) for post in posts]
    if not ids:
        return 0
    files = {url for post in posts for url in _files(post)}
    for column in _GO_WITH_THE_POST:
        _erase(column, ids, db)
    # Settled reports, and replies to and quotes of the post, outlive it.
    for column in (Report.post_id, PostModel.parent_post_id):
        db.query(column.class_).filter(column.in_(ids)).update(
            {column: None}, synchronize_session=False
        )
    _erase(PostModel.id, ids, db)
    db.commit()
    for url in files:
        if not _still_used(url, db):
            delete_public_object(url)
    return len(ids)


def purge_blogs(db: Session) -> int:
    ids = [int(blog.id) for blog in _expired(BlogPost, Report.blog_id, db)]
    if ids:
        _erase(BlogView.blog_post_id, ids, db)
        db.query(Report).filter(Report.blog_id.in_(ids)).update(
            {Report.blog_id: None}, synchronize_session=False
        )
        _erase(BlogPost.id, ids, db)
        db.commit()
    return len(ids)


def purge_deleted(db: Session) -> None:
    purge_posts(db)
    purge_blogs(db)
