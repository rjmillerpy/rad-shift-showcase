"""Where a person's data lives, and what deleting their account does to each place.

Every column that links a row to an account is listed here with what happens
to it. tests/account/test_data_map.py fails when a new table links to users
and isn't listed, so nothing can be forgotten by accident.

ERASE      the rows go. Anything that hangs off them goes too, or, where it is
           someone else's (a reply to the person's post, a report about it),
           stays and loses the link (app/account/deletion.py).
DETACH     the row stays, as someone else's or the group's, without the link.
KEEP       a moderation record. It stays, pointing at the emptied account,
           which keeps its number and nothing else: no name, email, password,
           profile, settings or birthdate. Safety records outlive accounts so
           that an abuser can't erase the evidence by leaving.

Outside the database:
- Files: profile pictures, banners and every file of an erased post, story,
  group message or widget are deleted from storage.
- Rate-limit windows are keyed by username; they're erased too.
- Analytics events carry no account (app/web_analytics: engagements only, with
  a daily salt), so there is nothing to erase.
- Server logs and the Kafka engagement stream hold user ids until their own
  retention ends; they are not rewritten.
"""

from dataclasses import dataclass
from enum import Enum


class Action(str, Enum):
    ERASE = "erase"
    DETACH = "detach"
    KEEP = "keep"


@dataclass(frozen=True)
class Place:
    table: str
    column: str
    action: Action
    why: str
    # Goes in the person's export (their own rows). Secrets never do.
    export: bool = True


# Columns never exported, wherever they appear.
SECRET_COLUMNS = frozenset(
    {
        "password_hash",
        "two_step_secret",
        "two_step_last_step",
        "code_hash",
        "verification_token",
        "verification_token_expires",
        "token_hash",
        "ciphertext",
        "encrypted_backup",
        "wrapped_key",
        "ip_hash",
    }
)

_E, _D, _K = Action.ERASE, Action.DETACH, Action.KEEP

PLACES: tuple[Place, ...] = (
    # Their own content, and everything about it.
    Place("posts", "user_id", _E, "their posts, replies and drafts"),
    Place("blog_posts", "user_id", _E, "their blog posts"),
    Place("stories", "user_id", _E, "their stories"),
    Place("community_notes", "author_id", _E, "notes they wrote"),
    Place("widgets", "author_id", _E, "widgets they made; installs of them go too"),
    Place("custom_graphs", "admin_user_id", _E, "charts they made on the admin dashboard"),
    Place("amble_avatars", "user_id", _E, "their Amble avatar"),
    Place("amble_content_cursors", "user_id", _E, "where they were in Amble", export=False),
    Place("generator_profiles", "user_id", _E, "a feed generator posting as them"),
    # What they did to other people's things.
    Place("post_like", "user_id", _E, "likes"),
    Place("post_laughs", "user_id", _E, "laughs"),
    Place("post_saves", "user_id", _E, "saved posts"),
    Place("post_reactions", "user_id", _E, "reactions and their notes"),
    Place("post_shares", "user_id", _E, "shares"),
    Place("reposts", "user_id", _E, "reposts"),
    Place("slop", "user_id", _E, "slop flags"),
    Place(
        "post_seen",
        "user_id",
        _E,
        "posts shown in their home feed, so old popular ones aren't repeated",
    ),
    Place("community_note_ratings", "rater_id", _E, "ratings of notes"),
    Place("blog_views", "user_id", _E, "blog posts they read"),
    Place("story_views", "viewer_id", _E, "stories they watched"),
    Place("widget_installs", "user_id", _E, "widgets they installed"),
    Place("widget_likes", "user_id", _E, "widgets they liked"),
    Place("widget_saves", "user_id", _E, "widgets they saved"),
    Place("widget_reviews", "user_id", _E, "their widget reviews"),
    Place("widget_data", "user_id", _E, "what their widgets stored"),
    # Learning: private to them.
    Place("recall_cards", "user_id", _E, "saves they asked to bring back, with their questions"),
    Place("recall_answers", "user_id", _E, "how those questions went"),
    Place("learning_calls", "user_id", _E, "their calls and how they turned out"),
    Place("learning_settings", "user_id", _E, "their learning settings"),
    # Who they know.
    Place("followers", "follower_id", _E, "who they follow"),
    Place("followers", "followed_id", _E, "who follows them"),
    Place("user_blocks", "blocker_id", _E, "people they blocked"),
    Place("user_blocks", "blocked_id", _E, "people who blocked them", export=False),
    Place("notifications", "user_id", _E, "their notifications"),
    Place("notifications", "actor_id", _E, "notifications about what they did", export=False),
    # Signing in.
    Place("user_sessions", "user_id", _E, "where they're signed in"),
    Place("two_step_backup_codes", "user_id", _E, "backup codes for two-step sign-in"),
    Place(
        "coordination_clusters",
        "reviewed_by",
        Action.DETACH,
        "the moderator who reviewed a coordination cluster",
    ),
    Place("account_links", "user_id", _E, "pending email changes and reset links"),
    # Private messages: their keys go, so what's left couldn't be read anyway,
    # and the whole conversation goes with them.
    Place("dm_devices", "user_id", _E, "their message keys", export=False),
    Place("dm_key_backups", "user_id", _E, "their key backup", export=False),
    Place("dm_conversations", "user_a_id", _E, "their conversations"),
    Place("dm_conversations", "user_b_id", _E, "their conversations"),
    Place("dm_conversations", "requested_by", _E, "message requests they sent"),
    Place("dm_messages", "sender_id", _E, "messages they sent"),
    # Group chats carry on without them.
    Place("group_members", "user_id", _E, "the groups they're in"),
    Place("group_messages", "sender_id", _E, "what they said in groups"),
    Place("group_reactions", "user_id", _E, "their reactions in groups"),
    Place("group_ballots", "user_id", _E, "their votes in groups"),
    Place("group_poll_ballots", "user_id", _E, "their answers to chat polls"),
    Place("group_rsvps", "user_id", _E, "their answers to chat events"),
    Place("group_posters", "user_id", _E, "being named a poster in announcement chats"),
    Place("group_invitations", "user_id", _E, "invitations to them"),
    Place("group_invitations", "invited_by", _E, "invitations they sent"),
    Place("group_links", "created_by", _E, "invite links they made"),
    Place("group_votes", "opened_by", _E, "votes they opened"),
    Place("group_votes", "target_user_id", _E, "votes about them"),
    Place("group_bans", "user_id", _E, "bans from groups"),
    Place("group_chats", "created_by", _D, "groups they started stay with the members"),
    # Learning in groups: what they wrote goes, like their messages.
    Place("group_month_bits", "created_by", _E, "weekly bits they added to a group's month"),
    Place("group_month_joins", "user_id", _E, "months they joined in groups"),
    Place("group_month_suggestions", "suggested_by", _E, "what they suggested for a month"),
    Place("group_month_votes", "user_id", _E, "their votes on suggestions"),
    Place("group_board_pins", "pinned_by", _E, "what they pinned to group boards"),
    Place("group_board_pin_edits", "edited_by", _E, "their edits to pins"),
    Place("group_board_strings", "added_by", _E, "strings they tied on boards"),
    Place("pick_likes", "user_id", _E, "picks they said they were into"),
    Place("picks_shown", "user_id", _E, "which daily picks they were shown"),
    Place("pick_settings", "user_id", _E, "whether their picks are personal"),
    Place("other_side_shown", "user_id", _E, 'the day\'s other-side post and "fewer like this"'),
    Place("group_months", "created_by", _D, "a group's months stay with the group"),
    Place("group_boards", "created_by", _D, "a group's boards stay with the group"),
    Place("group_bans", "banned_by", _D, "bans they made stay in force"),
    Place("group_bans", "confirmed_by", _D, "bans they confirmed stay in force"),
    Place("group_actions", "actor_id", _D, "a group's history stays"),
    Place("group_actions", "target_user_id", _D, "a group's history stays"),
    # Chat tools: channels, pins, slow modes and closed threads stay with the group.
    Place("group_channels", "created_by", _D, "channels they made stay with the group"),
    Place("group_pins", "pinned_by", _D, "messages they pinned stay pinned"),
    Place("group_slow_modes", "set_by", _D, "slow modes they set stay until they end"),
    Place("group_threads", "closed_by", _D, "threads they closed stay closed"),
    Place("group_threads", "opened_by", _D, "threads they opened stay open"),
    Place("group_posters", "granted_by", _D, "posters they named stay posters"),
    # Widgets belong to the chat; games end with either player's account.
    Place("group_widgets", "created_by", _D, "widgets they added stay with the chat"),
    Place("group_widgets", "updated_by", _D, "widgets they last changed keep the change"),
    Place("group_widgets", "archived_by", _D, "widgets they removed stay removed"),
    Place("group_games", "started_by", _E, "games of one letter over they started"),
    Place("group_games", "partner", _E, "games of one letter over they were asked to play"),
    Place("group_games", "ended_by", _D, "games they ended stay ended"),
    # Moderation records.
    Place("reports", "reporter_user_id", _K, "reports they made", export=False),
    Place("reports", "reported_user_id", _K, "reports about them", export=False),
    Place("reports", "reviewed_by", _K, "reports they reviewed", export=False),
    Place("widget_reports", "reporter_user_id", _K, "widget reports they made", export=False),
    Place("admin_actions", "admin_user_id", _K, "moderation they did", export=False),
    Place("admin_actions", "affected_user_id", _K, "moderation of them"),
    Place("moderation_appeals", "user_id", _K, "their appeals"),
    Place("moderation_appeals", "decided_by", _K, "appeals they decided", export=False),
    Place("ban_proposals", "user_id", _K, "bans proposed for them", export=False),
    Place("ban_proposals", "proposed_by", _K, "bans they proposed", export=False),
    Place("ban_proposals", "decided_by", _K, "bans they decided", export=False),
    Place("widgets", "reviewed_by", _K, "widgets they reviewed for the store", export=False),
    Place("amble_binding_overrides", "updated_by", _K, "Amble settings they changed", export=False),
)


def places(action: Action | None = None) -> tuple[Place, ...]:
    return tuple(p for p in PLACES if action is None or p.action == action)
