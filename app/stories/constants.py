"""Stories: short posts on a profile that disappear after a day."""

STORY_LIFETIME_SECONDS = 86_400
# Kept this long after they expire (moderators may need them), then deleted
# unless a report about them is still open.
STORY_KEEP_SECONDS = 7 * 86_400
STORIES_PER_DAY = 20
STORY_TEXT_MAX = 280
MAX_STORY_VIEWERS = 500
PURGE_BATCH = 200
STORY_IMAGE_S3_KEY_PREFIX = "stories"

# Backgrounds for text stories: white text reads on every one (WCAG AA, 4.5:1+).
BACKGROUNDS = {
    "midnight": "#1d1b4f",
    "plum": "#6b1f63",
    "ember": "#9a2d12",
    "forest": "#1f5c35",
    "ocean": "#0b4f7c",
    "slate": "#33404f",
    "berry": "#8c1c4a",
    "ink": "#111111",
}
DEFAULT_BACKGROUND = "midnight"

ERROR_STORY_EMPTY = "A story needs text, a picture or a widget"
ERROR_STORY_LIMIT = f"You can post up to {STORIES_PER_DAY} stories a day"
ERROR_STORY_NOT_FOUND = "Story not found"
