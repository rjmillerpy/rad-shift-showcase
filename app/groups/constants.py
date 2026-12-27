"""Limits and words for private group chats."""

DAY = 86_400

ROLE_OWNER = "owner"
ROLE_ADMIN = "admin"
ROLE_MEMBER = "member"
RANK = {ROLE_MEMBER: 0, ROLE_ADMIN: 1, ROLE_OWNER: 2}

ACTIVE = "active"
LEFT = "left"
REMOVED = "removed"  # by an admin, a ban or a site moderator

KIND_TEXT = "text"
KIND_POST = "post"
KIND_SYSTEM = "system"

ENDED_BY_OWNER = "owner"
ENDED_EMPTY = "empty"
ENDED_BY_MODERATORS = "moderators"

INVITE = "invite"
REVIVE = "revive"
FORK = "fork"
PENDING = "pending"
ACCEPTED = "accepted"
DECLINED = "declined"

MAX_MEMBERS = 250
# A reading club (app/learning/clubs.py) is a small group chat about one post.
CLUB_MAX_MEMBERS = 8
MAX_CHATS = 100  # a person can be in
NEW_CHATS_PER_DAY = 10
MAX_NAME = 80
MAX_RULES = 15
MAX_RULE_CHARS = 200
MAX_TEXT = 4_000
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_INVITED_AT_ONCE = 50
INVITES_PER_DAY = 200
MAX_LINKS = 10
LINK_DAYS = 7
MAX_LINK_USES = 250
MAX_REACTIONS_PER_MESSAGE = 20
PAGE = 50
MAX_HISTORY_SEGMENTS = 10
IMAGE_S3_KEY_PREFIX = "group_images"

# Deleted messages and ended chats stay hidden this long (for open reports,
# and so a chat can be revived), then they're deleted for good.
KEEP_SECONDS = 30 * DAY

# Bans expire by default. 0: removed, free to come back with an invite.
BAN_DAYS = (0, 1, 7, 30)
MUTE_HOURS = (1, 8, 24, 72, 168)
# After this many bans and removals in a day, an admin's power to do either
# pauses until a site moderator has looked.
BAN_BRAKE = 10

# Members can overrule admins in chats bigger than this.
VOTE_MIN_MEMBERS = 20
VOTE_SECONDS = 3 * DAY
VOTE_MIN_BALLOTS = 5
VOTE_REPEAT_SECONDS = 30 * DAY
VOTE_OVERTURN_BAN = "overturn_ban"
VOTE_REMOVE_ADMIN = "remove_admin"
OPEN = "open"
PASSED = "passed"
FAILED = "failed"
# What a passed vote protects: no new ban for a week, no admin role for a month.
SHIELD_SECONDS = 7 * DAY
NO_ADMIN_SECONDS = 30 * DAY

REPORT_CONTEXT = 20  # messages kept on each side of a reported one

NOT_FOUND = "Chat not found"
MESSAGE_NOT_FOUND = "Message not found"
CHAT_FULL = "This chat is full"
TOO_MANY_CHATS = f"You can be in up to {MAX_CHATS} chats"
ADMINS_ONLY = "Only this chat's admins can do that"
SITE_DECISION = "RadShift's moderators decided this, so it can be changed only by appealing to them"
OWNER_ONLY = "Only this chat's owner can do that"
RULES_CHANGED = "The rules changed while you were reading them: have another look"
INVITE_GONE = "This invite isn't available any more"
MINOR_NEEDS_FRIEND = "Under 18, you can join a chat by link only if you follow someone in it"
# Under-18s and adults never share a chat; someone who joined young may stay until this age.
TEEN_GRACE_AGE = 20
AGES_APART = "Group chats keep under-18s and adults apart, so you can't join this one"
BRAKE = (
    f"You've removed {BAN_BRAKE} people today, so your ban power is paused until a site "
    "moderator has looked. Mutes and message removal still work."
)

# Slice 2 chat tools (approved 2026-12-23 with Codex's recommended defaults).
MAX_CHANNELS = 20  # open ones; archived ones don't count
MAX_CHANNEL_NAME = 40
MAX_PINS = 5  # per channel (main chat counts as one)
SLOW_SECONDS = (0, 30, 120, 300, 900)  # 0: off
SLOW_HOURS = (1, 8, 24)  # how long a slow mode lasts; null keeps it on
MAIN = 0  # main chat, where a channel id is wanted
TOOL_OFF = "Turn that tool on in the chat's settings first"
CHANNEL_GONE = "Channel not found"
ARCHIVED = "This channel is archived: it can be read but not added to"
THREAD_CLOSED = "This thread is closed"

# Polls and events (stage A2).
KIND_POLL = "poll"
KIND_EVENT = "event"
POLL_OPTIONS = (2, 6)
MAX_POLL_TEXT = 200
MAX_OPTION = 80
POLL_HOURS = (1, 24, 72)
POLL_MAX_SECONDS = 7 * DAY
RSVP_ANSWERS = ("going", "maybe", "cant")
RSVP_TOTALS_FROM = 3  # below this many answers even totals stay hidden
MAX_EVENT_TITLE = 80
MAX_EVENT_PLACE = 120
EVENT_MAX_AHEAD = 366 * DAY
EVENT_MAX_LENGTH = 14 * DAY

# Announcement chats (slice 2, stage B).
KIND_ANNOUNCE = "announce"
ANNOUNCE_MAX_MEMBERS = 5000
STAFF_SHOWN = 50  # people listed with an announcement chat; the rest come from member search
MEMBERS_PAGE = 30
POSTERS_ONLY = "Only the people the owner named can post here"
THREAD_NOT_OPEN = "Replies open when a poster opens a thread on this post"
NOT_HERE = "Announcement chats don't have that"

# ── Slice 3: widgets, one letter over, catch-up ──────────────────────
WIDGET_KINDS = ("list", "tally", "note")
MAX_WIDGETS = 20  # live ones per chat
MAX_WIDGET_NAME = 40
MAX_LIST_ITEMS = 100
MAX_ITEM_TEXT = 200
MAX_COUNTERS = 12
MAX_COUNTER_LABEL = 40
MAX_COUNT = 9999
MAX_NOTE = 2000
WIDGET_NOT_FOUND = "Widget not found"
CHANGED_FIRST = "Someone changed this first"
KIND_GAME = "game"
GAME_WORD_LENGTH = 4
GAME_ASK_DAYS = 7
GAME_ASKED, GAME_DECLINED, GAME_ON, GAME_ENDED = "asked", "declined", "on", "ended"
GAME_NOT_FOUND = "Game not found"
CATCH_UP_FROM = 500  # unread messages before the catch-up card shows (owner, 2026-12-26)
CATCH_UP_THREADS = 3
CATCH_UP_EACH = 5  # pins, polls and events listed at most
