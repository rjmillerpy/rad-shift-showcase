"""Blackpill posts: marked, and hidden wherever content is recommended.

Decided 2026-12-28 (roadmap Phase 2, before launch). Blackpill here means
posts pushing the view that a person's life, looks or dating prospects are
hopeless and nothing can change it. Someone saying they feel low, asking for
help, sharing recovery or criticising the ideology is not blackpill, and is
never marked or buried for it.

Marked by the author when posting, or by a moderator (appealable). Hidden by
default everywhere a reader meets posts: feeds, search, replies, saved posts,
profiles, group chats and a direct link (the author still sees their own); an adult may choose to see it in
Settings → Algorithm ("show_blackpill"), a minor never can, and anyone whose
age isn't known is treated as not yet allowed.
"""

import typing
from enum import StrEnum

from sqlalchemy.orm import Query

from app.auth.age import is_adult
from app.auth.models import User
from app.posts.models import PostModel


class BlackpillBy(StrEnum):
    AUTHOR = "author"
    MODERATOR = "moderator"


# The report reason readers pick (frontend ReportModal); only reports with
# exactly this reason are settled by a blackpill label.
BLACKPILL_REASON = "Blackpill (hopeless take on looks, dating or life)"
# Reasons, lower-cased, that are only about blackpill: the full one and the bare word.
BLACKPILL_ONLY_REASONS = (BLACKPILL_REASON.lower(), "blackpill")


def is_blackpill_only(reason: str | None) -> bool:
    """Whether a report's reason is only a blackpill complaint (not mixed, not free text)."""
    return (reason or "").strip().lower() in BLACKPILL_ONLY_REASONS


def may_see_blackpill(viewer: User | None) -> bool:
    """Only an adult who chose to (signed out, minors and unknown ages never)."""
    if viewer is None or not is_adult(viewer.birthdate):  # type: ignore[arg-type]
        return False
    settings = typing.cast(dict[str, typing.Any] | None, viewer.algo_settings) or {}
    return settings.get("show_blackpill") is True  # a stored "false" string is not a yes


def hidden_from(post: PostModel, viewer: User | None) -> bool:
    """A marked post this reader may not see; its author always may."""
    if post.blackpill is None or may_see_blackpill(viewer):
        return False
    return viewer is None or bool(viewer.id != post.user_id)


def hide_blackpill(query: Query[PostModel], viewer: User | None) -> Query[PostModel]:
    if may_see_blackpill(viewer):
        return query
    return query.filter(PostModel.blackpill.is_(None))
