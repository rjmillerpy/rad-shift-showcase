"""Posting, listing, viewing and tidying up stories.

A story is up from created_at until expires_at (a day). "Up" is decided in
SQL on every read, so nothing has to run on time for a story to disappear;
purge_old_stories deletes them for good a week later, keeping any that a
report is still waiting on.
"""

from typing import Any, cast

from fastapi import HTTPException, UploadFile
from sqlalchemy import ColumnElement, and_, exists, func
from sqlalchemy.orm import Session

from app.admin.models import Report
from app.auth.models import User
from app.blocks.service import is_blocked
from app.posts.constants import WIDGET_APPROVED
from app.profile.service import store_public_image
from app.widgets.models import Widget

from .constants import (
    BACKGROUNDS,
    ERROR_STORY_EMPTY,
    ERROR_STORY_LIMIT,
    ERROR_STORY_NOT_FOUND,
    MAX_STORY_VIEWERS,
    PURGE_BATCH,
    STORIES_PER_DAY,
    STORY_IMAGE_S3_KEY_PREFIX,
    STORY_KEEP_SECONDS,
    STORY_LIFETIME_SECONDS,
)
from .models import Story, StoryView

REPORT_PENDING = "pending"


def _live(now: int) -> ColumnElement[bool]:
    return and_(
        _is(Story.expires_at > now), Story.removed_at.is_(None), _is(Story.created_at <= now)
    )


def _ids(rows: Any) -> list[int]:
    return [int(row[0]) for row in rows]


def _is(clause: object) -> ColumnElement[bool]:
    return cast(ColumnElement[bool], clause)


def _widget(story: Story) -> dict | None:
    widget = story.widget
    if widget is None or widget.status != WIDGET_APPROVED:
        return None
    return {"id": widget.id, "title": widget.title, "icon_emoji": widget.icon_emoji,
            "width": widget.default_width, "height": widget.default_height}  # fmt: skip


def story_out(story: Story, owner: User, viewer: User | None, seen: bool) -> dict:
    return {
        "id": story.id,
        "username": owner.username,
        "text": story.text,
        "background": story.background,
        "background_color": BACKGROUNDS.get(str(story.background), BACKGROUNDS["midnight"]),
        "image_url": story.image_url,
        "widget": _widget(story),
        "created_at": story.created_at,
        "expires_at": story.expires_at,
        "seen": seen,
        "is_mine": viewer is not None and viewer.id == owner.id,
    }


def _shareable_widget(widget_id: int | None, db: Session) -> int | None:
    if widget_id is None:
        return None
    widget = db.get(Widget, widget_id)
    if widget is None or widget.status != WIDGET_APPROVED:
        raise HTTPException(status_code=400, detail="Only widgets in the store can go in a story")
    widget.shares = (widget.shares or 0) + 1  # type: ignore[assignment]
    return int(widget.id)


def create_story(
    user: User, text: str | None, background: str, widget_id: int | None,
    image: UploadFile | None, db: Session, now: int,
) -> Story:  # fmt: skip
    text = (text or "").strip() or None
    if text is None and image is None and widget_id is None:
        raise HTTPException(status_code=400, detail=ERROR_STORY_EMPTY)
    posted_today = (
        db.query(func.count(Story.id))
        .filter(_is(Story.user_id == user.id), _is(Story.created_at > now - 86_400))
        .scalar()
    )
    if posted_today >= STORIES_PER_DAY:
        raise HTTPException(status_code=429, detail=ERROR_STORY_LIMIT)
    widget = _shareable_widget(widget_id, db)
    image_url = None
    if image is not None:
        ok, url_or_error = store_public_image(user, image, STORY_IMAGE_S3_KEY_PREFIX)
        if not ok:
            raise HTTPException(status_code=400, detail=url_or_error)
        image_url = url_or_error
    story = Story(user_id=user.id, text=text, background=background, image_url=image_url,
                  widget_id=widget, created_at=now, expires_at=now + STORY_LIFETIME_SECONDS)  # fmt: skip
    db.add(story)
    db.commit()
    purge_old_stories(db, now)
    return story


def live_stories(owner: User, viewer: User | None, db: Session, now: int) -> list[dict]:
    """The owner's stories that are up, oldest first (the order they play in)."""
    if owner.is_banned or (viewer is not None and is_blocked(int(owner.id), int(viewer.id), db)):
        return []
    stories = (
        db.query(Story)
        .filter(Story.user_id == owner.id, _live(now))
        .order_by(Story.created_at, Story.id)
        .all()
    )
    seen: set[int] = set()
    if viewer is not None and stories:
        seen = set(_ids(db.query(StoryView.story_id).filter(
            _is(StoryView.viewer_id == viewer.id), StoryView.story_id.in_([s.id for s in stories])
        )))  # fmt: skip
    return [story_out(s, owner, viewer, s.id in seen) for s in stories]


def story_summary(owner: User, viewer: User | None, db: Session, now: int) -> tuple[int, bool]:
    """(stories up, whether the viewer has seen every one) for the profile ring."""
    if owner.is_banned or (viewer is not None and is_blocked(int(owner.id), int(viewer.id), db)):
        return 0, False
    ids = _ids(db.query(Story.id).filter(_is(Story.user_id == owner.id), _live(now)))
    if not ids or viewer is None:
        return len(ids), False
    if viewer.id == owner.id:
        return len(ids), True
    seen = (
        db.query(func.count(StoryView.id))
        .filter(StoryView.viewer_id == viewer.id, StoryView.story_id.in_(ids))
        .scalar()
    )
    return len(ids), seen >= len(ids)


def live_story(story_id: int, db: Session, now: int) -> Story:
    story = db.query(Story).filter(Story.id == story_id, _live(now)).first()
    owner = db.get(User, story.user_id) if story else None
    if story is None or owner is None or owner.is_banned:
        raise HTTPException(status_code=404, detail=ERROR_STORY_NOT_FOUND)
    return story


def mark_viewed(story: Story, viewer: User, db: Session, now: int) -> None:
    if viewer.id == story.user_id or is_blocked(int(story.user_id), int(viewer.id), db):
        return
    already = (
        db.query(StoryView.id)
        .filter(StoryView.story_id == story.id, StoryView.viewer_id == viewer.id)
        .first()
    )
    if already is None:
        db.add(StoryView(story_id=story.id, viewer_id=viewer.id, unix_timestamp=now))
        db.commit()


def own_story(story_id: int, user: User, db: Session) -> Story:
    story = db.query(Story).filter(Story.id == story_id, Story.user_id == user.id).first()
    if story is None:
        raise HTTPException(status_code=404, detail=ERROR_STORY_NOT_FOUND)
    return story


def viewers_of(story: Story, db: Session) -> list[dict]:
    rows: list[Any] = (
        db.query(User.username, StoryView.unix_timestamp)
        .join(StoryView, StoryView.viewer_id == User.id)
        .filter(StoryView.story_id == story.id)
        .order_by(StoryView.unix_timestamp.desc())
        .limit(MAX_STORY_VIEWERS)
        .all()
    )
    return [{"username": name, "viewed_at": at} for name, at in rows]


def purge_old_stories(db: Session, now: int) -> int:
    """Delete stories a week past expiry, a batch at a time, unless a report waits on them."""
    waiting = exists().where(Report.story_id == Story.id, Report.status == REPORT_PENDING)
    ids = _ids(
        db.query(Story.id)
        .filter(_is(Story.expires_at < now - STORY_KEEP_SECONDS), ~waiting)
        .limit(PURGE_BATCH)
    )
    if ids:
        db.query(StoryView).filter(StoryView.story_id.in_(ids)).delete(synchronize_session=False)
        db.query(Report).filter(Report.story_id.in_(ids)).update(
            {"story_id": None}, synchronize_session=False
        )
        db.query(Story).filter(Story.id.in_(ids)).delete(synchronize_session=False)
        db.commit()
    return len(ids)
