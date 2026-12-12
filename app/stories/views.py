"""Story endpoints, served under /stories."""

import time

from fastapi import APIRouter, Depends, File, Form, HTTPException, Path, UploadFile
from sqlalchemy.orm import Session

from app.admin.models import ReportTarget
from app.admin.reports import file_report
from app.auth.models import User
from app.common.db import get_db
from app.common.deps import optional_user, required_user, verified_user
from app.common.utils import get_user
from app.posts.schema import ReportRequest
from app.profile.constants import MAX_USERNAME_PATH_LEN

from .constants import DEFAULT_BACKGROUND, STORY_TEXT_MAX
from .schema import Background, StoriesResponse, StoryOut, StoryStatus, StoryViewersResponse
from .service import (
    create_story,
    live_stories,
    live_story,
    mark_viewed,
    own_story,
    story_out,
    viewers_of,
)

stories_router = APIRouter()


@stories_router.post("")
def post_story(
    text: str | None = Form(None, max_length=STORY_TEXT_MAX),
    background: Background = Form(DEFAULT_BACKGROUND),
    widget_id: int | None = Form(None),
    image: UploadFile | None = File(None),
    user: User = Depends(verified_user),
    db: Session = Depends(get_db),
) -> StoryOut:
    """Post a story: text on a background, a picture, a store widget, or a mix. Up for a day."""
    picture = image if image is not None and image.filename else None
    story = create_story(user, text, background, widget_id, picture, db, int(time.time()))
    return StoryOut.model_validate(story_out(story, user, user, seen=True))


@stories_router.get("/user/{username}")
def stories_of(
    username: str = Path(..., max_length=MAX_USERNAME_PATH_LEN),
    viewer: User | None = Depends(optional_user),
    db: Session = Depends(get_db),
) -> StoriesResponse:
    owner = get_user(username, db)
    if owner is None:
        raise HTTPException(status_code=404, detail="User not found")
    return StoriesResponse.model_validate(
        {"stories": live_stories(owner, viewer, db, int(time.time()))}
    )


@stories_router.post("/{story_id}/view")
def view_story(
    story_id: int, user: User = Depends(required_user), db: Session = Depends(get_db)
) -> StoryStatus:
    now = int(time.time())
    mark_viewed(live_story(story_id, db, now), user, db, now)
    return StoryStatus(status="seen")


@stories_router.get("/{story_id}/viewers")
def story_viewers(
    story_id: int, user: User = Depends(required_user), db: Session = Depends(get_db)
) -> StoryViewersResponse:
    """Who saw your story (yours only)."""
    viewers = viewers_of(own_story(story_id, user, db), db)
    return StoryViewersResponse.model_validate({"viewers": viewers, "count": len(viewers)})


@stories_router.delete("/{story_id}")
def delete_story(
    story_id: int, user: User = Depends(required_user), db: Session = Depends(get_db)
) -> StoryStatus:
    story = own_story(story_id, user, db)
    story.removed_at = int(time.time())  # type: ignore[assignment]
    db.commit()
    return StoryStatus(status="deleted")


@stories_router.post("/{story_id}/report")
def report_story(
    story_id: int,
    body: ReportRequest,
    user: User = Depends(verified_user),
    db: Session = Depends(get_db),
) -> StoryStatus:
    story = live_story(story_id, db, int(time.time()))
    if story.user_id == user.id:
        raise HTTPException(status_code=400, detail="You can't report your own story")
    status = file_report(ReportTarget.STORY, int(story.id), user, body.reason, db,
                         owner_id=int(story.user_id))  # fmt: skip
    return StoryStatus(status=status)
