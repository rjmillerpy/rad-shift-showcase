"""Request schemas, the PostResponse DTO, and the response envelopes every
posts endpoint returns (rule 46: one schema per response shape, defined here
as the single source of truth).
"""

from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.common.schema import FrozenModel

from .candidates import MAX_SEEN_AT_ONCE
from .constants import (
    DEFAULT_SEARCH_LIMIT,
    MAX_DUNKS_AT_ONCE,
    MAX_POST_TEXT_CHARS,
    MAX_REPORT_REASON_LENGTH,
    MAX_SEARCH_CHARS,
    MAX_SEARCH_LIMIT,
)
from .models import MAX_TOPIC_LENGTH


class PostCreateRequest(BaseModel):
    text: str = Field(..., max_length=MAX_POST_TEXT_CHARS)
    post_metadata: str = "{}"
    is_draft: bool = False
    parent_post_id: int | None = None
    is_reply: bool = False


class SlopRequest(BaseModel):
    reason: str = Field(..., min_length=1)


class ReportRequest(BaseModel):
    """Why a post breaks the rules; moderators read it in the admin queue."""

    reason: str = Field(..., min_length=1, max_length=MAX_REPORT_REASON_LENGTH)


@dataclass
class PostResponse:
    """Internal DTO used by the feed/serializer layers.

    Not a Pydantic model on purpose — it's serialised with `dataclasses.asdict`
    on the view boundary and the dataclass gives cheaper construction (rule 63
    — avoid unnecessary Pydantic validation on the hot path).
    """

    id: int
    text: str
    likes: int
    shares: int
    reposts: int
    saves: int
    laughs: int
    liked_by_me: bool
    # Nullable in the database (legacy rows), so it must not fail validation.
    unix_timestamp: int | None
    post_metadata: dict
    username: str
    profile_picture_url: str | None
    image_url: str | None
    video_url: str | None
    audio_url: str | None
    image_urls: list[str] | None = None
    # Every size each image is available at, original included, keyed by
    # width: {url: {"480": webp url, "2000": url}} (a srcset's candidates).
    image_variants: dict[str, dict[str, str]] | None = None
    document_urls: list[str] | None = None
    replies_count: int = 0
    quotes_count: int = 0
    slop_count: int = 0
    reposted_by: list[str] | None = None
    reposted_by_me: bool | None = None
    is_followed_by_me: bool | None = None
    is_saved_by_me: bool | None = None
    laughed_by_me: bool | None = None
    # Reactions that say something, by kind, and the viewer's own (app/posts/reactions.py).
    reactions: dict[str, int] | None = None
    my_reaction: str | None = None
    is_me: bool | None = None
    media_metadata: dict | None = None
    quoted_post: dict | None = None
    # It quotes or answers a post that was deleted or taken down.
    quote_unavailable: bool = False
    # When its text was last changed after publishing; GET /posts/{id}/edits has the rest.
    edited_at: int | None = None
    content_warning: str | None = None
    # Why the post is labelled AI-generated: author, content_credentials, moderator.
    ai_label: str | None = None
    # Marked blackpill (by its author or a moderator); shown only to adults who chose to see it.
    blackpill: bool = False
    # A reply's extras: what it is doing, and a link or a quote from the post it answers.
    reply_intent: str | None = None
    reply_source: dict | None = None
    # The community note shown under the post (id, text, source_url), if one is helpful.
    community_note: dict | None = None
    # The author's chosen sign for the Astrology mode, if they set one.
    zodiac_sign: str | None = None
    # The author is a program (a generator account): shown as a label.
    automated: bool = False
    # A store widget shared in the post (id, title, icon_emoji, width, height),
    # played inside it; null when there is none or it has left the store.
    widget: dict | None = None


# ── Response envelopes ─────────────────────────────────────────────────────
#
# The envelopes marked NOSONAR below hold PostResponse dataclasses.
# Sonar asks each model to set revalidate_instances itself; FrozenModel already
# sets it ("never": frozen, so nothing nested needs revalidating), and Sonar's
# rule doesn't follow the inheritance.


class PostPageResponse(FrozenModel):  # NOSONAR (S8978, see above)
    """One page of a feed or search."""

    posts: list[PostResponse]
    has_more: bool


class SavedPostsResponse(FrozenModel):  # NOSONAR (S8978, see above)
    posts: list[PostResponse]


class DraftsResponse(FrozenModel):  # NOSONAR (S8978, see above)
    drafts: list[PostResponse]


class SinglePostResponse(FrozenModel):  # NOSONAR (S8978, see above)
    post: PostResponse


class RepliesResponse(FrozenModel):  # NOSONAR (S8978, see above)
    replies: list[PostResponse]


class PostCreatedResponse(FrozenModel):
    message: str
    image_url: str | None
    image_urls: list[str] | None
    video_url: str | None
    audio_url: str | None
    document_urls: list[str] | None


class PostStatusResponse(FrozenModel):
    """Outcome of an action on one post (publish a draft, report slop, report it)."""

    status: str
    post_id: int


class PostEditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(..., max_length=MAX_POST_TEXT_CHARS)


class PostEditedResponse(FrozenModel):
    post_id: int
    text: str
    edited_at: int | None  # null for a draft


class EarlierVersion(FrozenModel):
    text: str
    replaced_at: int


class EarlierVersionsResponse(FrozenModel):
    """What a post said before each edit, newest first."""

    versions: list[EarlierVersion]


class LikeToggleResponse(FrozenModel):
    likes: int
    action: str


class LaughToggleResponse(FrozenModel):
    laughs: int
    action: str


class RepostToggleResponse(FrozenModel):
    reposts: int
    action: str


class SaveToggleResponse(FrozenModel):
    saves: int
    action: str


class ShareResponse(FrozenModel):
    share_url: str
    shares: int


class TagsResponse(FrozenModel):
    tags: list[str]


class UserSummary(FrozenModel):
    username: str
    bio: str | None
    profile_picture_url: str | None


class SupportLine(FrozenModel):
    name: str
    how: str  # call, text, chat or web
    contact: str
    url: str


class SupportPanel(FrozenModel):
    """Shown above results when a search is about suicide or self-harm (app/safety/support.py)."""

    headline: str
    body: str
    lines: list[SupportLine]
    country: str | None
    results_withheld: bool
    withheld_note: str | None


class SearchRequest(BaseModel):
    """A search sent in the body, so it stays out of addresses and access logs (app/safety)."""

    model_config = ConfigDict(extra="forbid")

    q: str = Field("", max_length=MAX_SEARCH_CHARS)
    offset: int = Field(0, ge=0)
    limit: int = Field(DEFAULT_SEARCH_LIMIT, ge=1, le=MAX_SEARCH_LIMIT)


class SupportPatternResponse(FrozenModel):
    """What the search page needs to tell, before sending, if support would show."""

    pattern: str
    flags: str


class SearchPageResponse(FrozenModel):  # NOSONAR (S8978, see "Response envelopes")
    posts: list[PostResponse]
    has_more: bool
    support: SupportPanel | None = None


class WhyThisPostResponse(FrozenModel):
    """Why a post is in your algo feed (app/posts/why.py)."""

    reasons: list[str]


class UserSearchResponse(FrozenModel):
    users: list[UserSummary]
    has_more: bool


class ChronicleSegment(FrozenModel):
    """A narrative chunk. `text` and `index` are present only on the segment
    types that use them, so the endpoint serialises with exclude_unset."""

    type: str
    text: str | None = None
    index: int | None = None


class ChronicleResponse(FrozenModel):  # NOSONAR (S8978, see above)
    posts: list[PostResponse]
    segments: list[ChronicleSegment]
    page: int
    has_more: bool
    cached: bool


class BranchResponse(FrozenModel):
    topic: str
    via: str  # the topic it grew from
    posts: int


class BranchPageResponse(FrozenModel):  # NOSONAR (S8978, see above)
    """Your content branches (app/posts/branches.py) and a page of posts on them."""

    branches: list[BranchResponse]
    posts: list[PostResponse]
    has_more: bool


class FollowedTopicsResponse(FrozenModel):
    topics: list[str]


class TopicRequest(BaseModel):
    topic: str = Field(..., min_length=1, max_length=MAX_TOPIC_LENGTH)


DunkKey = Annotated[str, StringConstraints(pattern=r"^[rw]:\d{1,12}$")]


class Dunk(FrozenModel):
    """A ratio moment to play once: you were ratioed, or you ratioed someone."""

    key: DunkKey
    kind: Literal["ratioed", "you_ratioed"]
    post_id: int
    post_text: str
    post_author: str
    reply_text: str | None = None  # your winning reply, for "you_ratioed"


class DunksResponse(FrozenModel):
    dunks: list[Dunk]


class DunksSeenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    keys: list[DunkKey] = Field(max_length=MAX_DUNKS_AT_ONCE)


class SeenRequest(BaseModel):
    """Posts that appeared on the reader's screen in the home feed."""

    model_config = ConfigDict(extra="forbid")

    post_ids: list[int] = Field(max_length=MAX_SEEN_AT_ONCE)


class DunkModeSetting(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool
