"""Post CRUD endpoints: create, get, replies, drafts, saved, publish.

The `/{post_id}` catch-all lives here and MUST be registered last (see
`views/__init__.py` for the include-order comment).
"""

from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.auth.models import User
from app.common.db import get_db
from app.common.deps import optional_user, required_user, verified_user
from app.safety.blackpill import BlackpillBy
from app.widgets.models import Widget

from ..changes import delete_post, earlier_versions, edit_post
from ..constants import ERROR_WIDGET_NOT_SHAREABLE, MAX_POST_TEXT_CHARS, WIDGET_APPROVED
from ..feeds import (
    get_replies_formatted,
    get_saved_posts_formatted,
    get_single_post_formatted,
    get_user_drafts_formatted,
)
from ..models import MAX_CONTENT_WARNING_LENGTH, AiLabel, PostModel
from ..reply_extras import MAX_SOURCE_QUOTE_LENGTH, MAX_SOURCE_URL_LENGTH, ReplyIntent
from ..schema import (
    DraftsResponse,
    EarlierVersion,
    EarlierVersionsResponse,
    PostCreatedResponse,
    PostEditedResponse,
    PostEditRequest,
    PostStatusResponse,
    RepliesResponse,
    SavedPostsResponse,
    SinglePostResponse,
    WhyThisPostResponse,
)
from ..search import get_full_metadata
from ..service import create_post, publish_draft
from ..uploads import get_multimedia_urls
from ..why import reasons as why_reasons

router = APIRouter()


def _collect_upload_files(
    image: UploadFile | None,
    images: list[UploadFile],
    video: UploadFile | None,
    audio: UploadFile | None,
    documents: list[UploadFile],
) -> dict:
    """Fold every upload field into the single dict `get_multimedia_urls` wants."""
    files: dict = {"video": video, "audio": audio}
    if image and image.filename:
        files["image_0"] = image
    for i, img in enumerate(images):
        if img and img.filename:
            files[f"image_{i + 1}"] = img
    for i, doc in enumerate(documents):
        if doc and doc.filename:
            files[f"doc_{i}"] = doc
    return files


def _check_shareable_widget(widget_id: int | None, db: Session) -> None:
    """Only a widget the store shows (approved) can be shared; it plays in the post."""
    if widget_id is None:
        return
    widget = db.get(Widget, widget_id)
    if widget is None or widget.status != WIDGET_APPROVED:
        raise HTTPException(status_code=400, detail=ERROR_WIDGET_NOT_SHAREABLE)
    widget.shares = (widget.shares or 0) + 1


def _validated_metadata(text: str, post_metadata: str, db: Session) -> dict:
    """Check the text length and parse the metadata JSON, or raise 400."""
    if len(text) > MAX_POST_TEXT_CHARS:
        raise HTTPException(
            status_code=400,
            detail=f"Post text must be {MAX_POST_TEXT_CHARS} characters or fewer",
        )
    metadata = get_full_metadata(post_metadata, db)
    if metadata is None:
        raise HTTPException(status_code=400, detail="Invalid post metadata format")
    return metadata


def _created_response(media: dict, is_draft: bool) -> PostCreatedResponse:
    return PostCreatedResponse(
        message="Draft saved" if is_draft else "Post created",
        image_url=media["image_url"],
        image_urls=media["image_urls"],
        video_url=media["video_url"],
        audio_url=media["audio_url"],
        document_urls=media["document_urls"],
    )


@router.post("/add")
def add_post(
    text: str = Form(...),
    post_metadata: str = Form("{}"),
    image: UploadFile | None = File(None),
    images: list[UploadFile] = File(default=[]),
    video: UploadFile | None = File(None),
    audio: UploadFile | None = File(None),
    documents: list[UploadFile] = File(default=[]),
    is_draft: bool = Form(False),
    parent_post_id: int | None = Form(None),
    is_reply: bool = Form(False),
    content_warning: str | None = Form(None, max_length=MAX_CONTENT_WARNING_LENGTH),
    # The author's own "Made with AI" disclosure.
    ai_generated: bool = Form(False),
    blackpill: bool = Form(False),
    # A store widget to share in the post, played inside it.
    widget_id: int | None = Form(None),
    # A reply's extras (app/posts/reply_extras.py): what it is doing, and a
    # link or a passage quoted from the post it answers.
    reply_intent: ReplyIntent | None = Form(None),
    source_url: str | None = Form(None, max_length=MAX_SOURCE_URL_LENGTH),
    source_quote: str | None = Form(None, max_length=MAX_SOURCE_QUOTE_LENGTH),
    user: User = Depends(verified_user),
    db: Session = Depends(get_db),
) -> PostCreatedResponse:
    metadata = _validated_metadata(text, post_metadata, db)
    _check_shareable_widget(widget_id, db)
    unix_timestamp = int(datetime.now().timestamp())
    all_files = _collect_upload_files(image, images, video, audio, documents)
    media = get_multimedia_urls(all_files, user.username, unix_timestamp)

    create_post(
        text,
        metadata,
        unix_timestamp,
        user,
        media["image_url"],
        media["video_url"],
        media["audio_url"],
        db,
        image_urls=media["image_urls"],
        document_urls=media["document_urls"],
        media_metadata=media["media_metadata"],
        parent_post_id=parent_post_id,
        is_draft=is_draft,
        is_reply=is_reply,
        content_warning=(content_warning or "").strip() or None,
        ai_label=_ai_label(ai_generated, media["ai_content_credentials"]),
        blackpill=BlackpillBy.AUTHOR.value if blackpill else None,
        widget_id=widget_id,
        reply_intent=reply_intent,
        source_url=source_url,
        source_quote=source_quote,
    )
    return _created_response(media, is_draft)


@router.post("/drafts/publish/{post_id}")
def publish_draft_view(
    post_id: int,
    user: User = Depends(required_user),
    db: Session = Depends(get_db),
) -> PostStatusResponse:
    return PostStatusResponse.model_validate(publish_draft(post_id, user, db))


@router.get("/saved")
def get_saved(
    user: User = Depends(required_user),
    db: Session = Depends(get_db),
) -> SavedPostsResponse:
    posts = get_saved_posts_formatted(user, db)
    return SavedPostsResponse(posts=posts)


@router.get("/drafts")
def get_drafts(
    user: User = Depends(required_user),
    db: Session = Depends(get_db),
) -> DraftsResponse:
    drafts = get_user_drafts_formatted(user, db)
    return DraftsResponse(drafts=drafts)


@router.get("/{post_id}")
def get_single_post(
    post_id: int,
    current_user: User | None = Depends(optional_user),
    db: Session = Depends(get_db),
) -> SinglePostResponse:
    post = get_single_post_formatted(post_id, db=db, current_user=current_user)
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")
    return SinglePostResponse(post=post)


@router.get("/{post_id}/why")
def why_this_post(
    post_id: int,
    current_user: User | None = Depends(optional_user),
    db: Session = Depends(get_db),
) -> WhyThisPostResponse:
    """What placed this post in your algo feed: your settings and signals, in plain words."""
    if not get_single_post_formatted(post_id, db=db, current_user=current_user):
        raise HTTPException(status_code=404, detail="Post not found")
    post = db.get(PostModel, post_id)
    return WhyThisPostResponse(reasons=why_reasons(post, current_user, db))


@router.get("/{post_id}/replies")
def get_post_replies(
    post_id: int,
    current_user: User | None = Depends(optional_user),
    db: Session = Depends(get_db),
) -> RepliesResponse:
    replies = get_replies_formatted(
        parent_post_id=post_id,
        db=db,
        current_user=current_user,
    )
    return RepliesResponse(replies=replies)


@router.put("/{post_id}")
def edit_own_post(
    post_id: int,
    body: PostEditRequest,
    user: User = Depends(verified_user),
    db: Session = Depends(get_db),
) -> PostEditedResponse:
    post = edit_post(post_id, body.text, user, db)
    return PostEditedResponse.model_validate(
        {"post_id": post.id, "text": post.text, "edited_at": post.edited_at}
    )


@router.delete("/{post_id}")
def delete_own_post(
    post_id: int,
    user: User = Depends(required_user),
    db: Session = Depends(get_db),
) -> PostStatusResponse:
    delete_post(post_id, user, db)
    return PostStatusResponse(status="deleted", post_id=post_id)


@router.get("/{post_id}/edits")
def get_earlier_versions(
    post_id: int,
    current_user: User | None = Depends(optional_user),
    db: Session = Depends(get_db),
) -> EarlierVersionsResponse:
    # Only for a post this reader may open (not a draft, blocked or hidden one).
    if not get_single_post_formatted(post_id, db=db, current_user=current_user):
        raise HTTPException(status_code=404, detail="Post not found")
    return EarlierVersionsResponse(
        versions=[
            EarlierVersion(text=edit.text, replaced_at=edit.replaced_at)
            for edit in earlier_versions(post_id, db)
        ]
    )


def _ai_label(disclosed: bool, content_credentials: bool) -> AiLabel | None:
    """The author's own word first, then what an image's metadata said."""
    if disclosed:
        return AiLabel.AUTHOR
    if content_credentials:
        return AiLabel.CONTENT_CREDENTIALS
    return None
