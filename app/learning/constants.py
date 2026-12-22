"""Limits, timings and choices for learning (app/learning/)."""

from enum import StrEnum

DAY = 24 * 60 * 60

# A post excerpt, cut at a word: what "show me" reveals, and the library's text.
EXCERPT_CHARS = 280

# --- Remember this? (recall cards) ---
MAX_QUESTION_LENGTH = 200
# A new card first comes back after this.
FIRST_DUE_SECONDS = 2 * DAY
# One card a day: a shown card stays the day's card for this long.
SHOWN_FOR_SECONDS = 20 * 60 * 60
# Spacing, after SM-2 (Wozniak, 1990): each "got it" multiplies the gap by the
# card's ease; "not yet" brings it back tomorrow and lowers the ease.
FIRST_GOT_IT_DAYS = 3.0
NOT_YET_DAYS = 1.0
START_EASE = 2.5
MIN_EASE = 1.3
MAX_EASE = 3.0
EASE_UP = 0.1
EASE_DOWN = 0.2
MAX_INTERVAL_DAYS = 180.0


class RecallResult(StrEnum):
    GOT_IT = "got_it"
    NOT_YET = "not_yet"
    # Not an answer: it just comes back tomorrow.
    ANOTHER_TIME = "another_time"


# --- Your calls (predictions) ---
MAX_CALL_LENGTH = 280
MAX_NOTE_LENGTH = 280
MAX_CALL_HORIZON_SECONDS = 2 * 365 * DAY
MAX_OPEN_CALLS = 200
SETTLED_SHOWN = 20
ASK_LATER_SECONDS = 7 * DAY


class Confidence(StrEnum):
    MAYBE = "maybe"
    PROBABLY = "probably"
    PRETTY_SURE = "pretty_sure"


class Outcome(StrEnum):
    HAPPENED = "happened"
    DIDNT = "didnt"
    UNCLEAR = "unclear"
    # Not settled: asks again ASK_LATER_SECONDS on.
    LATER = "later"


# --- Looking back ---
LOOKBACK_SECONDS = 30 * DAY
LOOKBACK_LIMIT = 50
# The calibration sentence needs this many calls settled as happened/didnt,
# at least CALIBRATION_MIN_AT_LEVEL of them at one confidence, and then
# describes that confidence's last CALIBRATION_WINDOW.
CALIBRATION_MIN_SETTLED = 10
CALIBRATION_MIN_AT_LEVEL = 5
CALIBRATION_WINDOW = 10

# --- Saved (library) ---
LIBRARY_LIMIT = 500
MAX_CONNECTIONS = 3

# --- Reading clubs ---
CLUB_NAME_CHARS = 60
CLUB_NAME_PREFIX = "reading: "
CLUBS_SHOWN = 50
MEMBERS_SHOWN = 5

CARD_NOT_FOUND = "Card not found"
CALL_NOT_FOUND = "Call not found"
DUE_OUT_OF_RANGE = "Pick a date in the next two years"
TOO_MANY_CALLS = f"You have {MAX_OPEN_CALLS} open calls. Settle some first"
