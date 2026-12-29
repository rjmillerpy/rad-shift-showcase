"""Shared constants for the profile domain.

Defaults for the four settings surfaces (algo, bubble, chronicle, agora) live
here so schema, service, and views all reference the same source of truth.

The algo weight defaults are derived from `app.posts.feeds.AlgoWeights` so the
recommender-side defaults and the settings-page defaults cannot drift.
"""

from dataclasses import asdict

from app.posts.feeds import AlgoWeights
from app.posts.tailoring import (
    FOLLOWED_BOOST,
    INTEREST_BOOST,
    INTEREST_TOPICS,
    LEARN_KINDS,
    PREFERRED_BOOST,
)

# ── Profile picture upload ─────────────────────────────────────────────────

ALLOWED_PROFILE_PIC_EXTENSIONS = {"jpg", "jpeg", "png", "gif", "webp"}
PROFILE_PIC_CONTENT_TYPES = {
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "gif": "image/gif",
    "webp": "image/webp",
}
PROFILE_PIC_S3_KEY_PREFIX = "profile_pictures"
# Banners go through the same checks (type, readable image, metadata stripped).
PROFILE_BANNER_S3_KEY_PREFIX = "profile_banners"


# ── Profile page editor (Phase 6) ──────────────────────────────────────────

# Fonts a theme may pick, by name; the frontend maps each to a system font
# stack, so no font is ever fetched from another site.
PROFILE_FONTS = ("system", "serif", "mono", "rounded", "typewriter")
# WCAG 2.1 AA: body text needs 4.5:1 against its background; links and other
# large or non-text marks need 3:1.
MIN_TEXT_CONTRAST = 4.5
MIN_ACCENT_CONTRAST = 3.0

# Top Friends: MySpace's classic eight, chosen from the people you follow.
MAX_TOP_FRIENDS = 8

# Profile canvas source limits, in characters (each).
CANVAS_MAX_HTML_CHARS = 20_000
CANVAS_MAX_CSS_CHARS = 20_000


# ── Astrology sign (feed mode) ─────────────────────────────────────────────

ZODIAC_SIGNS = (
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
)


# ── Profile response ───────────────────────────────────────────────────────

MAX_USER_POSTS_ON_PROFILE = 100
MAX_USERNAME_PATH_LEN = 80


# ── Settings defaults ──────────────────────────────────────────────────────


def _algo_weight_defaults() -> dict:
    """Extract the weight portion of the algo settings from `AlgoWeights`."""
    weights = asdict(AlgoWeights())
    # AlgoWeights fields don't have the `_weight` suffix used at the API layer.
    return {f"{k}_weight": v for k, v in weights.items()}


DEFAULT_ALGO_SETTINGS: dict = {
    "engagement_enabled": True,
    **_algo_weight_defaults(),
    "randomness": 0.1,
    "interest_adaptation": 0.5,
    "category_diversity": 0.5,
    "show_followed_boost": True,
    "hide_seen_posts": False,
    "preferred_categories": [],
    "blocked_categories": [],
    "slop_filter": "hide",
    "slop_threshold": 0,
    "sink_community_slop": True,
    "ai_content": "show",
    # Adults only, off until they choose (app/safety/blackpill.py, decided 2026-12-28).
    "show_blackpill": False,
    # Full control of your feed (roadmap Phase 3, owner decided 2026-12-28). Each
    # default is what the feed did before the setting existed.
    "no_algorithm": False,
    "preferred_boost": PREFERRED_BOOST,
    "followed_boost": FOLLOWED_BOOST,
    "interest_boost": INTEREST_BOOST,
    "learn_from": list(LEARN_KINDS),
    "learning_paused": False,
    "max_in_a_row": 0,  # no limit
    "own_post_on_top": True,
    "other_side": True,
    "daily_picks": True,
    "less_categories": [],
    "list_mode": "automatic",  # or "manual" (only what you add) or "frozen" (kept as it was)
    "topic_min_reactions": 1,
    "topic_fade_days": 0,  # 0: never fade
    "max_topics": INTEREST_TOPICS,
}


DEFAULT_BUBBLE_SETTINGS: dict = {
    "animation_speed": 0.4,
    "bubble_density": 16,
    "show_media_previews": True,
    "show_avatars": True,
    "auto_drill_cooldown": 2000,
    "color_saturation": 1.0,
    "show_connection_lines": True,
    "custom_topics": [],
    "hidden_topics": [],
    "goal_prompt_enabled": True,
    "focus_timer_enabled": True,
    "depth_indicator_enabled": True,
}


DEFAULT_CHRONICLE_SETTINGS: dict = {
    "posts_per_page": 8,
    "narrative_style": "literary",
    "show_media_inline": True,
    "show_engagement_in_tooltip": True,
    "cache_duration_hours": 1,
    "title_prompt_enabled": True,
    "auto_advance": False,
    "font_size": 16,
    "line_height": 1.8,
    "theme": "parchment",
}


DEFAULT_AGORA_SETTINGS: dict = {
    "posts_per_page": 20,
    "sort_by": "algo",
    "show_avatars": True,
    "show_signatures": True,
    "show_post_counts": True,
    "show_join_dates": True,
    "highlight_op": True,
    "compact_mode": False,
    "theme": "classic",
}

# Streaks and badges (Phase 6). Days are UTC days (unix time // 86 400).
SECONDS_PER_DAY = 86_400
# How far back streaks and badges look, so every query stays bounded.
STREAK_WINDOW_DAYS = 400

# Music links on a profile (app/profile/music.py).
MAX_MUSIC_LINKS = 12
MAX_MUSIC_LINK_CHARS = 500


# The Soft Touch look (frontend revamp batch 0): material and colour theme ids,
# listed in app/profile/schema.Material and ColourTheme. None means "follow
# the device".
DEFAULT_APPEARANCE_SETTINGS: dict = {"material": None, "theme": None}

# Reading (Thinking-first design, Phase 1): how many posts a feed shows before
# its stopping point ("ok that's 20"), 0 meaning no stopping point, and whether
# the reading view hides counts, badges and reactions.
STOP_AFTER_CHOICES = (15, 20, 30, 0)
DEFAULT_READING_SETTINGS: dict = {"stop_after": 20, "reading_view": False}
