"""Profile API endpoints — /me, /me/*-settings, uploads, the page editor, /{username}."""

import typing
from collections.abc import Callable
from typing import Any, get_args

from fastapi import APIRouter, Depends, File, HTTPException, Path, UploadFile
from sqlalchemy.orm import Session

from app.admin.models import ReportTarget
from app.admin.reports import file_report
from app.auth.age import is_adult
from app.auth.models import User
from app.auth.sessions import read_token
from app.common.auth_jwt import AuthJWT, AuthJWTException
from app.common.db import get_db
from app.common.deps import required_user, verified_user
from app.common.schema import MessageResponse
from app.common.utils import get_user, is_suspended
from app.posts.interests import learned_interests
from app.posts.schema import ReportRequest
from app.posts.tailoring import INTEREST_REACTIONS, MAX_PREFERRED, interests_of, reader_settings
from app.posts.topics import normalize_topic
from app.safety.blackpill import may_see_blackpill

from .birthdate_views import birthdate_router
from .canvas_views import canvas_router
from .constants import (
    DEFAULT_AGORA_SETTINGS,
    DEFAULT_ALGO_SETTINGS,
    DEFAULT_APPEARANCE_SETTINGS,
    DEFAULT_BUBBLE_SETTINGS,
    DEFAULT_CHRONICLE_SETTINGS,
    DEFAULT_READING_SETTINGS,
    MAX_USERNAME_PATH_LEN,
    STOP_AFTER_CHOICES,
)
from .music_views import music_router
from .schema import (
    AgoraSettingsRequest,
    AgoraSettingsResponse,
    AlgoSettingsRequest,
    AlgoSettingsResponse,
    AppearanceSettingsRequest,
    AppearanceSettingsResponse,
    BubbleSettingsRequest,
    BubbleSettingsResponse,
    ChronicleSettingsRequest,
    ChronicleSettingsResponse,
    ColourTheme,
    LearnedInterestsResponse,
    Material,
    ProfileData,
    ProfilePictureReportResponse,
    ProfilePictureResponse,
    ProfileResponse,
    ProfileThemeRequest,
    ReadingSettingsRequest,
    ReadingSettingsResponse,
    TopFriendsRequest,
    TopFriendsResponse,
)
from .service import (
    UPLOAD_FAILED,
    _get_user_profile,
    _update_profile,
    _upload_profile_picture,
    apply_settings_update,
    get_merged_settings,
    has_canvas,
    remove_banner,
    set_theme,
    stored_theme,
    upload_banner,
)
from .top_friends import TopFriendsError, set_top_friends, top_friends_of

profile_router = APIRouter()


@profile_router.get("/me")
def get_my_profile(
    user: User = Depends(required_user),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    return ProfileResponse.model_validate(_get_user_profile(user, current_user=user, db=db))


@profile_router.put("/me")
def update_profile(
    data: ProfileData,
    user: User = Depends(required_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    _update_profile(user, data, db)
    return MessageResponse(message="Profile updated")


@profile_router.post("/me/upload-profile-pic")
def upload_profile_picture(
    file: UploadFile = File(...),
    user: User = Depends(required_user),
    db: Session = Depends(get_db),
) -> ProfilePictureResponse:
    if file.filename == "":
        raise HTTPException(status_code=400, detail="Empty filename")

    success, url_or_error = _upload_profile_picture(user, {"file": file}, db)
    if not success:
        raise HTTPException(status_code=500, detail=url_or_error)
    return ProfilePictureResponse(message="Profile picture uploaded", url=url_or_error)


# ── Profile page editor: theme, banner, Top Friends ───────────────────────


@profile_router.get("/me/theme")
def get_theme(user: User = Depends(required_user)) -> ProfileThemeRequest:
    return ProfileThemeRequest(theme=stored_theme(user))


@profile_router.put("/me/theme")
def update_theme(
    body: ProfileThemeRequest,
    user: User = Depends(required_user),
    db: Session = Depends(get_db),
) -> ProfileThemeRequest:
    """Save the theme (checked for readable contrast), or null for the default look."""
    return ProfileThemeRequest(theme=set_theme(user, body.theme, db))


@profile_router.post("/me/upload-banner")
def upload_profile_banner(
    file: UploadFile = File(...),
    user: User = Depends(required_user),
    db: Session = Depends(get_db),
) -> ProfilePictureResponse:
    if file.filename == "":
        raise HTTPException(status_code=400, detail="Empty filename")
    success, url_or_error = upload_banner(user, file, db)
    if not success:
        status = 500 if url_or_error == UPLOAD_FAILED else 400
        raise HTTPException(status_code=status, detail=url_or_error)
    return ProfilePictureResponse(message="Banner uploaded", url=url_or_error)


@profile_router.delete("/me/banner")
def delete_profile_banner(
    user: User = Depends(required_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    remove_banner(user, db)
    return MessageResponse(message="Banner removed")


@profile_router.get("/me/top-friends")
def get_top_friends(
    user: User = Depends(required_user),
    db: Session = Depends(get_db),
) -> TopFriendsResponse:
    return TopFriendsResponse.model_validate({"top_friends": top_friends_of(user, db)})


@profile_router.put("/me/top-friends")
def update_top_friends(
    body: TopFriendsRequest,
    user: User = Depends(required_user),
    db: Session = Depends(get_db),
) -> TopFriendsResponse:
    """Replace the list, in order; everyone on it must be someone you follow."""
    try:
        friends = set_top_friends(user, body.usernames, db)
    except TopFriendsError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    return TopFriendsResponse.model_validate({"top_friends": friends})


# ── Settings (algo / bubble / chronicle / agora) ────────────────────────────
#
# The four settings surfaces are otherwise-identical GET+PUT pairs. We keep
# the routes explicit so the OpenAPI docs stay clean, but each handler is a
# two-line delegation to the shared service helpers.


@profile_router.get("/me/algo-settings")
def get_algo_settings(user: User = Depends(required_user)) -> AlgoSettingsResponse:
    return _algo_out(user, get_merged_settings(user, "algo_settings", DEFAULT_ALGO_SETTINGS))


@profile_router.put("/me/algo-settings")
def update_algo_settings(
    body: AlgoSettingsRequest,
    user: User = Depends(required_user),
    db: Session = Depends(get_db),
) -> AlgoSettingsResponse:
    if body.show_blackpill and not is_adult(user.birthdate):  # type: ignore[arg-type]
        raise HTTPException(status_code=403, detail=ADULTS_ONLY)
    _preferred_within_cap(user, body)
    extra = _one_level_per_topic(user, body)
    kept = _list_to_keep(user, body, extra, db)
    remove: tuple[str, ...] = ()
    if kept is not None and body.list_mode == "frozen":
        extra["frozen_topics"] = kept
    elif kept is not None:
        remove = ("frozen_topics",)
    merged = apply_settings_update(
        user, "algo_settings", DEFAULT_ALGO_SETTINGS, body, db, extra=extra, remove=remove
    )
    return _algo_out(user, merged)


_LEVELS = ("preferred_categories", "less_categories", "blocked_categories")


def _preferred_within_cap(user: User, body: AlgoSettingsRequest) -> None:
    """At most MAX_PREFERRED "more" topics, except a longer list saved before the cap.

    Such a list sent back unchanged (or shorter) is fine, so saving any other
    setting never fails; it can't grow past what it was.
    """
    sent = body.preferred_categories
    if sent is None or len(sent) <= MAX_PREFERRED:
        return
    stored = list(reader_settings(user).get("preferred_categories") or [])
    if len(sent) > len(stored) or not set(sent) <= set(stored):
        raise HTTPException(
            status_code=422, detail=f"You can pick up to {MAX_PREFERRED} topics to see more of."
        )


def _one_level_per_topic(user: User, body: AlgoSettingsRequest) -> dict[str, Any]:
    """A topic is "more", "less" or "block", never two: what was just sent wins.

    Returns the other stored lists with the sent topics taken out. A topic
    newly sent in two lists at once is refused; one that was already in two
    (saved before this rule) and is sent back that way keeps the level the
    ranking gives it (block, then less, then more), so other saves still work.
    """
    sent = {k: getattr(body, k) for k in _LEVELS if getattr(body, k) is not None}
    stored = typing.cast(dict[str, Any], user.algo_settings or {})
    old_levels = _levels_of(stored)
    seen: dict[str, str] = {}
    out: dict[str, Any] = {}
    for level in reversed(_LEVELS):  # block first: the ranking's precedence
        for topic in filter(None, map(normalize_topic, sent.get(level) or [])):
            if seen.get(topic, level) == level:
                seen[topic] = level
            elif {seen[topic], level} <= old_levels.get(topic, set()):
                out.setdefault(level, list(sent[level]))
                out[level] = [t for t in out[level] if normalize_topic(t) != topic]
            else:
                raise HTTPException(status_code=422, detail=f"“{topic}” can only have one level.")
    for level in _LEVELS:
        if level in sent or not stored.get(level):
            continue
        kept = [t for t in stored[level] if normalize_topic(t) not in seen]
        if len(kept) != len(stored[level]):
            out[level] = kept
    return out


def _levels_of(settings: dict[str, Any]) -> dict[str, set[str]]:
    """Every level each stored topic has (more than one only in older settings)."""
    levels: dict[str, set[str]] = {}
    for level in _LEVELS:
        for topic in filter(None, map(normalize_topic, settings.get(level) or [])):
            levels.setdefault(topic, set()).add(level)
    return levels


def _list_to_keep(
    user: User, body: AlgoSettingsRequest, extra: dict[str, Any], db: Session
) -> dict | None:
    """Freezing keeps the topics as they are right now; leaving frozen forgets them.

    None when nothing changes. Asking for frozen again when no list was kept
    (an earlier save failed) keeps it now.
    """
    stored = typing.cast(dict[str, Any], user.algo_settings or {})
    before = stored.get("list_mode", "automatic")
    if body.list_mode == "frozen" and (before != "frozen" or "frozen_topics" not in stored):
        intended = {**stored, **body.model_dump(exclude_unset=True), **extra}
        return interests_of(user, db, live=True, settings=intended)
    if body.list_mode is not None and body.list_mode != "frozen" and before == "frozen":
        return {}
    return None


ADULTS_ONLY = "Only adults can choose to see blackpill posts."


def _algo_out(user: User, settings: dict) -> AlgoSettingsResponse:
    """The settings, with show_blackpill as it really applies (false for anyone not an adult)."""
    return AlgoSettingsResponse.model_validate(
        {
            **settings,
            "show_blackpill": may_see_blackpill(user),
            "blackpill_allowed": is_adult(user.birthdate),  # type: ignore[arg-type]
        }
    )


@profile_router.get("/me/interests")
def get_learned_interests(
    user: User = Depends(required_user), db: Session = Depends(get_db)
) -> LearnedInterestsResponse:
    """What the feed learned you like, with why; nothing new is stored."""
    return LearnedInterestsResponse.model_validate(
        {"topics": learned_interests(user, db), "reactions_counted": INTEREST_REACTIONS}
    )


@profile_router.get("/me/bubble-settings")
def get_bubble_settings(user: User = Depends(required_user)) -> BubbleSettingsResponse:
    return BubbleSettingsResponse.model_validate(
        get_merged_settings(user, "bubble_settings", DEFAULT_BUBBLE_SETTINGS)
    )


@profile_router.put("/me/bubble-settings")
def update_bubble_settings(
    body: BubbleSettingsRequest,
    user: User = Depends(required_user),
    db: Session = Depends(get_db),
) -> BubbleSettingsResponse:
    return BubbleSettingsResponse.model_validate(
        apply_settings_update(user, "bubble_settings", DEFAULT_BUBBLE_SETTINGS, body, db)
    )


@profile_router.get("/me/chronicle-settings")
def get_chronicle_settings(user: User = Depends(required_user)) -> ChronicleSettingsResponse:
    return ChronicleSettingsResponse.model_validate(
        get_merged_settings(user, "chronicle_settings", DEFAULT_CHRONICLE_SETTINGS)
    )


@profile_router.put("/me/chronicle-settings")
def update_chronicle_settings(
    body: ChronicleSettingsRequest,
    user: User = Depends(required_user),
    db: Session = Depends(get_db),
) -> ChronicleSettingsResponse:
    return ChronicleSettingsResponse.model_validate(
        apply_settings_update(user, "chronicle_settings", DEFAULT_CHRONICLE_SETTINGS, body, db)
    )


@profile_router.get("/me/agora-settings")
def get_agora_settings(user: User = Depends(required_user)) -> AgoraSettingsResponse:
    return AgoraSettingsResponse.model_validate(
        get_merged_settings(user, "agora_settings", DEFAULT_AGORA_SETTINGS)
    )


@profile_router.put("/me/agora-settings")
def update_agora_settings(
    body: AgoraSettingsRequest,
    user: User = Depends(required_user),
    db: Session = Depends(get_db),
) -> AgoraSettingsResponse:
    return AgoraSettingsResponse.model_validate(
        apply_settings_update(user, "agora_settings", DEFAULT_AGORA_SETTINGS, body, db)
    )


def _appearance(settings: dict) -> AppearanceSettingsResponse:
    """Ids the frontend no longer offers (a retired material) read back as None."""
    known = {
        "material": get_args(Material),
        "theme": get_args(ColourTheme),
    }
    return AppearanceSettingsResponse.model_validate(
        {
            key: settings.get(key) if settings.get(key) in allowed else None
            for key, allowed in known.items()
        }
    )


@profile_router.get("/me/appearance-settings")
def get_appearance_settings(user: User = Depends(required_user)) -> AppearanceSettingsResponse:
    """The Soft Touch material and colour theme saved on the account."""
    return _appearance(
        get_merged_settings(user, "appearance_settings", DEFAULT_APPEARANCE_SETTINGS)
    )


@profile_router.put("/me/appearance-settings")
def update_appearance_settings(
    body: AppearanceSettingsRequest,
    user: User = Depends(required_user),
    db: Session = Depends(get_db),
) -> AppearanceSettingsResponse:
    return _appearance(
        apply_settings_update(user, "appearance_settings", DEFAULT_APPEARANCE_SETTINGS, body, db)
    )


def _reading(settings: dict) -> ReadingSettingsResponse:
    """A stored value the app no longer offers reads back as the default."""
    stop_after = settings.get("stop_after")
    reading_view = settings.get("reading_view")
    return ReadingSettingsResponse(
        stop_after=stop_after
        if stop_after in STOP_AFTER_CHOICES and not isinstance(stop_after, bool)
        else DEFAULT_READING_SETTINGS["stop_after"],
        reading_view=reading_view
        if isinstance(reading_view, bool)
        else DEFAULT_READING_SETTINGS["reading_view"],
    )


@profile_router.get("/me/reading-settings")
def get_reading_settings(user: User = Depends(required_user)) -> ReadingSettingsResponse:
    """Where feeds stop, and whether the reading view is on."""
    return _reading(get_merged_settings(user, "reading_settings", DEFAULT_READING_SETTINGS))


@profile_router.put("/me/reading-settings")
def update_reading_settings(
    body: ReadingSettingsRequest,
    user: User = Depends(required_user),
    db: Session = Depends(get_db),
) -> ReadingSettingsResponse:
    # null means "leave it": both fields always have a value to fall back to.
    body = ReadingSettingsRequest(**body.model_dump(exclude_none=True))
    return _reading(
        apply_settings_update(user, "reading_settings", DEFAULT_READING_SETTINGS, body, db)
    )


@profile_router.post("/{username}/report-picture")
def report_profile_picture(
    body: ReportRequest,
    username: str = Path(..., min_length=1, max_length=MAX_USERNAME_PATH_LEN),
    user: User = Depends(verified_user),
    db: Session = Depends(get_db),
) -> ProfilePictureReportResponse:
    """Report someone's profile picture to the moderators (admin reports queue)."""
    return _report_profile_part(ReportTarget.PROFILE_PICTURE, username, body, user, db)


@profile_router.post("/{username}/report-banner")
def report_profile_banner(
    body: ReportRequest,
    username: str = Path(..., min_length=1, max_length=MAX_USERNAME_PATH_LEN),
    user: User = Depends(verified_user),
    db: Session = Depends(get_db),
) -> ProfilePictureReportResponse:
    """Report someone's profile banner to the moderators (admin reports queue)."""
    return _report_profile_part(ReportTarget.PROFILE_BANNER, username, body, user, db)


@profile_router.post("/{username}/report-canvas")
def report_profile_canvas(
    body: ReportRequest,
    username: str = Path(..., min_length=1, max_length=MAX_USERNAME_PATH_LEN),
    user: User = Depends(verified_user),
    db: Session = Depends(get_db),
) -> ProfilePictureReportResponse:
    """Report someone's profile layout (their own HTML and CSS) to the moderators."""
    return _report_profile_part(ReportTarget.PROFILE_CANVAS, username, body, user, db)


# What each reportable part of a profile is called, and whether a user has one.
_PROFILE_PARTS: dict[ReportTarget, tuple[str, Callable[[User], bool]]] = {
    ReportTarget.PROFILE_PICTURE: ("picture", lambda owner: bool(owner.profile_picture_url)),
    ReportTarget.PROFILE_BANNER: ("banner", lambda owner: bool(owner.banner_url)),
    ReportTarget.PROFILE_CANVAS: ("layout", has_canvas),
}


def _report_profile_part(
    target: ReportTarget, username: str, body: ReportRequest, user: User, db: Session
) -> ProfilePictureReportResponse:
    label, present = _PROFILE_PARTS[target]
    owner = get_user(username, db)
    if owner is None or owner.is_hidden or not present(owner):
        raise HTTPException(status_code=404, detail=f"Profile {label} not found")
    if owner.id == user.id:
        raise HTTPException(status_code=400, detail=f"You can't report your own {label}")
    outcome = file_report(target, int(owner.id), user, body.reason, db)
    return ProfilePictureReportResponse(status=outcome, username=owner.username)


# ── Public profile — /{username} is a catch-all so it stays LAST ───────────


@profile_router.get("/{username}")
def get_user_profile(
    username: str = Path(..., min_length=1, max_length=MAX_USERNAME_PATH_LEN),
    Authorize: AuthJWT = Depends(),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    user = get_user(username, db)
    if not user or user.is_leaving:
        raise HTTPException(status_code=404, detail="User not found")

    current_user = None
    try:
        read_token(Authorize, db)
        subject = Authorize.get_jwt_subject()
        if subject:
            current_user = get_user(subject, db)
            if current_user is not None and is_suspended(current_user):
                current_user = None  # banned or suspended: views like an anonymous visitor
    except AuthJWTException:
        current_user = None  # Public read; unauth OK by design.
    return ProfileResponse.model_validate(_get_user_profile(user, current_user=current_user, db=db))


# The canvas endpoints (canvas_views.py) ride on this router: one router per
# prefix (app/main.py). Each has two or more segments, so the single-segment
# /{username} catch-all above never takes them.
profile_router.include_router(canvas_router)
profile_router.include_router(music_router)
profile_router.include_router(birthdate_router)
