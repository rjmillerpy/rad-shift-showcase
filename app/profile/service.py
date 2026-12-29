"""Business logic for the profile domain: build profile response, update bio,
upload the profile picture and banner, and the shared settings-get/set
primitive used by the four settings endpoints (algo, bubble, chronicle, agora).
"""

import logging
import re
import secrets
import time
from dataclasses import asdict
from datetime import UTC, datetime

from fastapi import UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth.models import User
from app.common.images import InvalidImageError, strip_metadata
from app.common.s3 import upload_fileobj_to_s3

from .badges import earned_badges, gather_facts
from .constants import (
    ALLOWED_PROFILE_PIC_EXTENSIONS,
    MAX_USER_POSTS_ON_PROFILE,
    PROFILE_BANNER_S3_KEY_PREFIX,
    PROFILE_PIC_CONTENT_TYPES,
    PROFILE_PIC_S3_KEY_PREFIX,
)
from .schema import ProfileData, ProfileTheme
from .streaks import current_streak, taking_part_days, utc_day
from .top_friends import top_friends_of

logger = logging.getLogger(__name__)


_S3_KEY_UNSAFE = re.compile(r"[^a-zA-Z0-9._-]")
# The one upload error that's the server's fault, not the file's.
UPLOAD_FAILED = "File upload failed"


def _get_user_profile(
    user: User,
    current_user: User | None = None,
    db: Session | None = None,
    posts_limit: int = MAX_USER_POSTS_ON_PROFILE,
) -> dict:
    from app.posts.models import PostModel
    from app.posts.serializer import build_post_responses
    from app.stories.service import story_summary  # it stores pictures through this module

    from .music_views import stored_music

    if db is None:
        db = Session.object_session(user)
    if db is None:
        raise ValueError("user is not attached to a session; pass db explicitly")

    posts = (
        db.query(PostModel)
        .filter(PostModel.user_id == user.id, PostModel.is_draft == False)  # noqa: E712
        .order_by(PostModel.unix_timestamp.desc(), PostModel.id.desc())
        .limit(posts_limit)
        .all()
    )
    post_responses = build_post_responses(posts, current_user, db)
    friends = top_friends_of(user, db)
    now = int(time.time())
    days = taking_part_days(int(user.id), db, now)
    streak = current_streak(days, utc_day(now))
    best_friend_streak = max((f["streak_days"] for f in friends), default=0)
    facts = gather_facts(user, days, has_canvas(user), best_friend_streak, db)
    story_count, stories_seen = story_summary(user, current_user, db, now)
    music = stored_music(user)
    return {
        "username": user.username,
        "bio": user.bio,
        "profile_picture_url": user.profile_picture_url,
        "zodiac_sign": user.zodiac_sign,
        "automated": bool(user.is_automated),
        "banner_url": user.banner_url,
        "has_canvas": has_canvas(user),
        "theme": stored_theme(user),
        "top_friends": friends,
        "streak": {"days": streak.days, "at_risk": streak.at_risk},
        "badges": earned_badges(facts),
        "music_links": music["links"],
        "profile_song": music["song"],
        "story_count": story_count,
        "stories_seen": stories_seen,
        "posts": [asdict(pr) for pr in post_responses],
    }


def stored_theme(user: User) -> ProfileTheme | None:
    """The user's theme, or None for the default look.

    Every theme is checked when it's saved; one that no longer passes (the
    rules got stricter since) falls back to the default instead of failing
    the whole profile.
    """
    if not user.profile_theme:
        return None
    try:
        return ProfileTheme.model_validate(user.profile_theme)
    except ValueError:
        logger.warning("Stored theme for user %s no longer validates; showing the default", user.id)
        return None


def set_theme(user: User, theme: ProfileTheme | None, db: Session) -> ProfileTheme | None:
    user.profile_theme = theme.model_dump() if theme else None
    db.commit()
    return theme


def _update_profile(user: User, data: ProfileData, db: Session) -> None:
    """Apply the fields the client actually sent (rule 20 — don't overwrite
    unset fields with None)."""
    updates = data.model_dump(exclude_unset=True)
    if "bio" in updates:
        user.bio = updates["bio"]
    if "profile_picture_url" in updates:
        user.profile_picture_url = updates["profile_picture_url"]
    if "zodiac_sign" in updates:
        user.zodiac_sign = updates["zodiac_sign"]
    db.commit()


def _extension_of(filename: str) -> str:
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def _upload_profile_picture(
    user: User,
    files: dict[str, UploadFile],
    db: Session,
) -> tuple[bool, str]:
    file = files.get("file")
    if not file:
        return False, "File not found"
    success, url_or_error = store_public_image(user, file, PROFILE_PIC_S3_KEY_PREFIX)
    if success:
        user.profile_picture_url = url_or_error
        db.commit()
    return success, url_or_error


def upload_banner(user: User, file: UploadFile, db: Session) -> tuple[bool, str]:
    """Store a new banner the same way as a profile picture; (ok, url or error)."""
    success, url_or_error = store_public_image(user, file, PROFILE_BANNER_S3_KEY_PREFIX)
    if success:
        user.banner_url = url_or_error
        db.commit()
    return success, url_or_error


def remove_banner(user: User, db: Session) -> None:
    user.banner_url = None
    db.commit()


def store_public_image(
    user: User, file: UploadFile, key_prefix: str, *, unguessable: bool = False
) -> tuple[bool, str]:
    """Check, clean and upload an image anyone can see; (ok, url or error).

    `unguessable`: for pictures only some people should find (group chats),
    the address is random and says nothing about who sent it or when.
    """

    extension = _extension_of(file.filename or "")
    if extension not in ALLOWED_PROFILE_PIC_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_PROFILE_PIC_EXTENSIONS))
        return False, f"File type not allowed. Accepted: {allowed}"

    try:
        # Profile images are public: no GPS or camera details (app/common/images.py).
        clean = strip_metadata(file.file, extension)
    except InvalidImageError as err:
        logger.warning("Rejected %s image for user %s: %s", key_prefix, user.id, err)
        return False, "File is not a readable image"

    safe_username = _S3_KEY_UNSAFE.sub("_", user.username)
    content_type = PROFILE_PIC_CONTENT_TYPES[extension]
    timestamp = int(datetime.now(UTC).timestamp())
    name = secrets.token_urlsafe(32) if unguessable else f"{safe_username}_{timestamp}"
    s3_key = f"{key_prefix}/{name}.{extension}"

    try:
        url = upload_fileobj_to_s3(clean.data, s3_key, content_type=content_type)
    except Exception as exc:  # noqa: BLE001
        # S3 upload is best-effort — botocore itself can raise `BotoCoreError`
        # or `ClientError`, and the transport layer beneath it (urllib3, ssl)
        # raises its own hierarchy. Rather than enumerate every possibility,
        # collapse any upload failure into a domain-level "failed" so the
        # caller can turn it into a clean 500. `logger.error` keeps the raw
        # exception in the log for triage (rule 14 satisfied by explicit log).
        logger.error("S3 upload failed for user %s: %s", user.id, exc)
        return False, UPLOAD_FAILED
    return True, url


# ── Settings helpers ───────────────────────────────────────────────────────


def get_merged_settings(user: User, attr_name: str, defaults: dict) -> dict:
    """Return `defaults` overlaid with whatever the user has stored on
    `user.<attr_name>` — the two callers (get + put) share this shape."""
    stored = getattr(user, attr_name) or {}
    return {**defaults, **stored}


def apply_settings_update(
    user: User,
    attr_name: str,
    defaults: dict,
    payload: BaseModel,
    db: Session,
    extra: dict | None = None,
    remove: tuple[str, ...] = (),
) -> dict:
    """Merge only the fields the client sent (`model_fields_set`) into the stored
    settings, then commit, all in one write: `extra` adds stored keys the
    caller worked out, `remove` drops stored keys.

    Builds a new dict rather than mutating the stored one: the column is a
    plain JSON type, so SQLAlchemy only detects a change on reassignment.
    Mutating in place meant every save after the first was silently dropped.
    """
    provided = payload.model_dump(exclude_unset=True)
    stored = {k: v for k, v in (getattr(user, attr_name) or {}).items() if k not in remove}
    current = {
        **stored,
        **{key: provided[key] for key in defaults if key in provided},
        **(extra or {}),
    }
    setattr(user, attr_name, current)
    db.commit()
    return {**defaults, **current}


def has_canvas(user: User) -> bool:
    return bool(user.profile_canvas_html or user.profile_canvas_css)


def set_canvas(user: User, html: str, css: str, db: Session) -> None:
    """Save the canvas source as written; blank HTML and CSS remove it."""
    user.profile_canvas_html = html or None  # type: ignore[assignment]
    user.profile_canvas_css = css or None  # type: ignore[assignment]
    db.commit()
