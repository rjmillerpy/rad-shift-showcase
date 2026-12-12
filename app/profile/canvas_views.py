"""Profile canvas endpoints: edit your own, preview it, show anyone's.

Included in profile_router (views.py), so served under /profile. Every path
here has two or more segments, so none meets its /{username} catch-all.
"""

from fastapi import APIRouter, Depends, HTTPException, Path
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.auth.models import User
from app.common.db import get_db
from app.common.deps import required_user
from app.common.utils import get_user

from .canvas import canvas_document, served_policy
from .constants import MAX_USERNAME_PATH_LEN
from .schema import CanvasPreviewResponse, ProfileCanvas
from .service import has_canvas, set_canvas

canvas_router = APIRouter()
CANVAS_NOT_FOUND = "Profile layout not found"


@canvas_router.get("/me/canvas")
def get_my_canvas(user: User = Depends(required_user)) -> ProfileCanvas:
    return ProfileCanvas(html=user.profile_canvas_html or "", css=user.profile_canvas_css or "")


@canvas_router.put("/me/canvas")
def update_my_canvas(
    body: ProfileCanvas,
    user: User = Depends(required_user),
    db: Session = Depends(get_db),
) -> ProfileCanvas:
    set_canvas(user, body.html, body.css, db)
    return body


@canvas_router.post("/me/canvas/preview")
def preview_my_canvas(
    body: ProfileCanvas, _user: User = Depends(required_user)
) -> CanvasPreviewResponse:
    """The page an unsaved canvas would show, cleaned exactly as the real one."""
    return CanvasPreviewResponse(document=canvas_document(body.html, body.css))


@canvas_router.get("/{username}/canvas", response_class=HTMLResponse)
def show_canvas(
    username: str = Path(..., min_length=1, max_length=MAX_USERNAME_PATH_LEN),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Someone's canvas, for the sandboxed frame on their profile."""
    owner = get_user(username, db)
    if owner is None or owner.is_banned or not has_canvas(owner):
        raise HTTPException(status_code=404, detail=CANVAS_NOT_FOUND)
    return HTMLResponse(
        canvas_document(owner.profile_canvas_html, owner.profile_canvas_css),  # type: ignore[arg-type]
        headers={
            "Content-Security-Policy": served_policy(),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-cache",
        },
    )
