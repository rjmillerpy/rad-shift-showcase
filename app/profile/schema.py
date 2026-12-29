"""Pydantic request and response schemas for profile endpoints.

The four `*SettingsRequest` models mirror the keys of `DEFAULT_*_SETTINGS` in
constants.py and are wired to the corresponding PUT endpoints so the API
boundary rejects unknown fields instead of silently ignoring them.
"""

from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.common.schema import FrozenModel
from app.posts.schema import PostResponse
from app.posts.tailoring import (
    MAX_FADE_DAYS,
    MAX_IN_A_ROW,
    MAX_INTEREST_BOOST,
    MAX_LIST_TOPICS,
    MAX_MIN_REACTIONS,
    MAX_TOPIC_BOOST,
)

from .constants import (
    CANVAS_MAX_CSS_CHARS,
    CANVAS_MAX_HTML_CHARS,
    MAX_MUSIC_LINK_CHARS,
    MAX_MUSIC_LINKS,
    MAX_TOP_FRIENDS,
    MAX_USERNAME_PATH_LEN,
)
from .theme import theme_problems

LearnKind = Literal["liked", "laughed", "saved", "shared", "reposted"]
ListMode = Literal["automatic", "manual", "frozen"]
# The most posts in a row one author may have, when the reader sets a limit.
SlopFilterMode = Literal["hide", "dim", "show", "only", "all_slop"]
# AI-labelled posts in ranked feeds: as usual, sunk like slop, or left out (app/posts/slop.py).
AiContentMode = Literal["show", "less", "hide"]
# Mirrors constants.ZODIAC_SIGNS (tests/profile/test_schema.py keeps them equal).
ZodiacSign = Literal[
    "Aries",
    "Taurus",
    "Gemini",
    "Cancer",
    "Leo",
    "Virgo",
    "Libra",
    "Scorpio",
    "Sagittarius",
    "Capricorn",
    "Aquarius",
    "Pisces",
]


# Mirrors constants.PROFILE_FONTS (tests/profile/test_schema.py keeps them equal).
ProfileFont = Literal["system", "serif", "mono", "rounded", "typewriter"]
# "#RRGGBB" only: no names, no shorthand, nothing a style sheet could misread.
HexColour = Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")]
Username = Annotated[str, StringConstraints(min_length=1, max_length=MAX_USERNAME_PATH_LEN)]


class ProfileTheme(BaseModel):
    """A profile's look: four colours and a font, checked for readable contrast."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    background: HexColour  # behind the whole page
    card: HexColour  # behind the profile's text
    text: HexColour
    accent: HexColour  # links, buttons, the banner's edge
    font: ProfileFont = "system"

    @model_validator(mode="after")
    def _readable(self) -> "ProfileTheme":
        problems = theme_problems(self.card, self.text, self.accent)
        if problems:
            raise ValueError("; ".join(problems))
        return self


class ProfileThemeRequest(BaseModel):
    theme: ProfileTheme | None  # None goes back to the site's default look


class TopFriendsRequest(BaseModel):
    """Usernames in display order, from the people you follow."""

    usernames: list[Username] = Field(max_length=MAX_TOP_FRIENDS)


class TopFriend(FrozenModel):
    username: str
    profile_picture_url: str | None
    # Days in a row you've both replied to, quoted or reposted each other.
    streak_days: int = 0
    streak_at_risk: bool = False  # alive, but not yet kept up today (UTC)


class StreakOut(FrozenModel):
    days: int = 0
    at_risk: bool = False


class BadgeOut(FrozenModel):
    id: str
    emoji: str
    name: str
    description: str


class ProfileData(BaseModel):
    bio: str | None = None
    profile_picture_url: str | None = None
    # Shown publicly in the Astrology feed mode; null clears it.
    zodiac_sign: ZodiacSign | None = None


class AlgoSettingsRequest(BaseModel):
    engagement_enabled: bool | None = None
    like_weight: float | None = None
    repost_weight: float | None = None
    share_weight: float | None = None
    laugh_weight: float | None = None
    save_weight: float | None = None
    slop_weight: float | None = None
    recency_weight: float | None = None
    randomness: float | None = None
    interest_adaptation: float | None = None
    category_diversity: float | None = None
    show_followed_boost: bool | None = None
    hide_seen_posts: bool | None = None
    # At most MAX_PREFERRED, checked in the view: an older, longer list sent back
    # unchanged is kept (see profile.views._preferred_within_cap).
    preferred_categories: list[str] | None = None
    blocked_categories: list[str] | None = None
    slop_filter: SlopFilterMode | None = None
    slop_threshold: int | None = None
    sink_community_slop: bool | None = None
    ai_content: AiContentMode | None = None
    show_blackpill: StrictBool | None = None  # a real true/false, never "yes" or 1
    no_algorithm: bool | None = None
    preferred_boost: float | None = Field(None, ge=0, le=MAX_TOPIC_BOOST)
    followed_boost: float | None = Field(None, ge=0, le=MAX_TOPIC_BOOST)
    interest_boost: float | None = Field(None, ge=0, le=MAX_INTEREST_BOOST)
    learn_from: list[LearnKind] | None = Field(None, max_length=5)
    learning_paused: bool | None = None
    max_in_a_row: int | None = Field(None, ge=0, le=MAX_IN_A_ROW)
    own_post_on_top: bool | None = None
    other_side: bool | None = None
    daily_picks: bool | None = None
    less_categories: list[str] | None = None
    list_mode: ListMode | None = None
    topic_min_reactions: int | None = Field(None, ge=1, le=MAX_MIN_REACTIONS)
    topic_fade_days: int | None = Field(None, ge=0, le=MAX_FADE_DAYS)
    max_topics: int | None = Field(None, ge=1, le=MAX_LIST_TOPICS)

    @field_validator("learn_from")
    @classmethod
    def _once_each(cls, kinds: list[str] | None) -> list[str] | None:
        return None if kinds is None else list(dict.fromkeys(kinds))

    @model_validator(mode="after")
    def _null_means_not_sent(self) -> "AlgoSettingsRequest":
        """An explicit null leaves that setting as it is (never stores a null)."""
        for name in [n for n in self.model_fields_set if getattr(self, n) is None]:
            self.__pydantic_fields_set__.discard(name)
        return self


class BubbleSettingsRequest(BaseModel):
    animation_speed: float | None = None
    bubble_density: int | None = None
    show_media_previews: bool | None = None
    show_avatars: bool | None = None
    auto_drill_cooldown: int | None = None
    color_saturation: float | None = None
    show_connection_lines: bool | None = None
    custom_topics: list[str] | None = None
    hidden_topics: list[str] | None = None
    goal_prompt_enabled: bool | None = None
    focus_timer_enabled: bool | None = None
    depth_indicator_enabled: bool | None = None


class ChronicleSettingsRequest(BaseModel):
    posts_per_page: int | None = None
    narrative_style: str | None = None
    show_media_inline: bool | None = None
    show_engagement_in_tooltip: bool | None = None
    cache_duration_hours: int | None = None
    title_prompt_enabled: bool | None = None
    auto_advance: bool | None = None
    font_size: int | None = None
    line_height: float | None = None
    theme: str | None = None


# Mirrors MATERIALS and THEMES in the frontend's src/lib/softtouch/materials.ts.
# A stored id the frontend has since dropped reads back as None.
Material = Literal[
    "rubber",
    "felt",
    "leather",
    "glass",
    "ceramic",
    "walnut",
    "marble",
    "paper",
    "linen",
    "carbon",
    "aluminium",
    "obsidian",
]
ColourTheme = Literal["white", "plum", "graphite", "teal", "tomato", "oat", "lilac"]


class AppearanceSettingsRequest(BaseModel):
    """Only the fields sent change; null clears one back to "follow the device"."""

    material: Material | None = None
    theme: ColourTheme | None = None


StopAfter = Literal[15, 20, 30, 0]


class ReadingSettingsRequest(BaseModel):
    """Only the fields sent change. stop_after 0 means no stopping point."""

    stop_after: StopAfter | None = None
    reading_view: bool | None = None


class AgoraSettingsRequest(BaseModel):
    posts_per_page: int | None = None
    sort_by: str | None = None
    show_avatars: bool | None = None
    show_signatures: bool | None = None
    show_post_counts: bool | None = None
    show_join_dates: bool | None = None
    highlight_op: bool | None = None
    compact_mode: bool | None = None
    theme: str | None = None


# ── Responses ──────────────────────────────────────────────────────────────
# Each *SettingsResponse is the full, resolved settings object (defaults
# overlaid with what the user saved), so every field is required.
# tests/profile/test_schema.py keeps the request models, these and the
# DEFAULT_*_SETTINGS dicts on the same set of keys.


class MusicLinkOut(FrozenModel):
    """A music link as shown: the service, what it is, and its player if it has one."""

    service: str
    service_name: str
    kind: Literal["profile", "artist", "track", "album", "playlist", "podcast"]
    url: str
    embed_url: str | None = None
    embed_height: int = 0


MusicLinkText = Annotated[str, StringConstraints(min_length=1, max_length=MAX_MUSIC_LINK_CHARS)]


class MusicSettings(BaseModel):
    """Your music links and profile song, as pasted."""

    model_config = ConfigDict(extra="forbid")

    links: list[MusicLinkText] = Field(default=[], max_length=MAX_MUSIC_LINKS)
    song: MusicLinkText | None = None


class MusicCheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: MusicLinkText


class MusicResponse(FrozenModel):
    links: list[MusicLinkOut]
    song: MusicLinkOut | None = None


class ProfileResponse(FrozenModel):
    username: str
    # Run by a program, not a person: shown as a label.
    automated: bool = False
    bio: str | None
    profile_picture_url: str | None
    zodiac_sign: ZodiacSign | None = None
    banner_url: str | None = None
    theme: ProfileTheme | None = None
    top_friends: list[TopFriend] = []
    has_canvas: bool = False
    # Days in a row they replied, reacted or saved something for later.
    streak: StreakOut = StreakOut()
    badges: list[BadgeOut] = []
    music_links: list[MusicLinkOut] = []
    profile_song: MusicLinkOut | None = None
    # Stories up now (app/stories), and whether the viewer has seen them all.
    story_count: int = 0
    stories_seen: bool = False
    posts: list[PostResponse]


class ProfilePictureResponse(FrozenModel):
    message: str
    url: str


class TopFriendsResponse(FrozenModel):
    top_friends: list[TopFriend]


class ProfileCanvas(BaseModel):
    """A profile canvas as its owner wrote it: HTML and CSS, both optional."""

    model_config = ConfigDict(extra="forbid")

    html: str = Field(default="", max_length=CANVAS_MAX_HTML_CHARS)
    css: str = Field(default="", max_length=CANVAS_MAX_CSS_CHARS)


class CanvasPreviewResponse(FrozenModel):
    """The page the canvas frame would show: cleaned, policy included."""

    document: str


class ProfilePictureReportResponse(FrozenModel):
    status: str  # "created", or "updated" when you'd already reported it
    username: str


class AlgoSettingsResponse(FrozenModel):
    engagement_enabled: bool
    like_weight: float
    repost_weight: float
    share_weight: float
    laugh_weight: float
    save_weight: float
    slop_weight: float
    recency_weight: float
    randomness: float
    interest_adaptation: float
    category_diversity: float
    show_followed_boost: bool
    hide_seen_posts: bool
    preferred_categories: list[str]
    blocked_categories: list[str]
    slop_filter: SlopFilterMode
    slop_threshold: int
    # Sink posts the community flags as slop (app/posts/slop.py), for "hide" and "dim".
    sink_community_slop: bool
    ai_content: AiContentMode
    # Adults only: always false for a minor or an unknown age, whatever is stored.
    show_blackpill: bool
    # Whether this person may choose show_blackpill at all (a known adult).
    blackpill_allowed: bool = False
    # Full control of your feed (app/posts/tailoring.py, app/posts/feeds.py).
    no_algorithm: bool
    preferred_boost: float
    followed_boost: float
    interest_boost: float
    learn_from: list[LearnKind]
    learning_paused: bool
    max_in_a_row: int  # 0: no limit
    own_post_on_top: bool
    other_side: bool
    daily_picks: bool  # the app hides the picks when off
    less_categories: list[str]
    list_mode: ListMode
    topic_min_reactions: int
    topic_fade_days: int  # 0: never fade
    max_topics: int


class LearnedTopic(FrozenModel):
    topic: str
    strength: float  # 1 for the strongest, the rest relative to it
    counts: dict[str, int]  # reaction kind ("liked", "saved", ...) -> posts
    reason: str  # "you liked 6 posts and saved 2 about this"
    level: str  # more, normal or block (from preferred / blocked topics)


class LearnedInterestsResponse(FrozenModel):
    """What the feed learned from your latest reactions (app/posts/interests.py)."""

    topics: list[LearnedTopic]
    reactions_counted: int  # the latest this many of each kind


class BubbleSettingsResponse(FrozenModel):
    animation_speed: float
    bubble_density: int
    show_media_previews: bool
    show_avatars: bool
    auto_drill_cooldown: int
    color_saturation: float
    show_connection_lines: bool
    custom_topics: list[str]
    hidden_topics: list[str]
    goal_prompt_enabled: bool
    focus_timer_enabled: bool
    depth_indicator_enabled: bool


class ChronicleSettingsResponse(FrozenModel):
    posts_per_page: int
    narrative_style: str
    show_media_inline: bool
    show_engagement_in_tooltip: bool
    cache_duration_hours: int
    title_prompt_enabled: bool
    auto_advance: bool
    font_size: int
    line_height: float
    theme: str


class AppearanceSettingsResponse(FrozenModel):
    material: Material | None
    theme: ColourTheme | None


class ReadingSettingsResponse(FrozenModel):
    stop_after: StopAfter
    reading_view: bool


class AgoraSettingsResponse(FrozenModel):
    posts_per_page: int
    sort_by: str
    show_avatars: bool
    show_signatures: bool
    show_post_counts: bool
    show_join_dates: bool
    highlight_op: bool
    compact_mode: bool
    theme: str
