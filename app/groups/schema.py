"""Group chat request and response shapes."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.common.schema import FrozenModel
from app.posts.schema import PostResponse
from app.profile.constants import MAX_USERNAME_PATH_LEN

from .constants import (
    MAX_CHANNEL_NAME,
    MAX_COUNTER_LABEL,
    MAX_EVENT_PLACE,
    MAX_EVENT_TITLE,
    MAX_INVITED_AT_ONCE,
    MAX_LINK_USES,
    MAX_NAME,
    MAX_NOTE,
    MAX_OPTION,
    MAX_POLL_TEXT,
    MAX_RULE_CHARS,
    MAX_RULES,
    MAX_WIDGET_NAME,
)

Username = Annotated[str, Field(min_length=1, max_length=MAX_USERNAME_PATH_LEN)]
# "site:spam", or "chat:" and the id of one of the chat's own rules.
RuleRef = Annotated[str, Field(pattern=r"^(site|chat):[a-z0-9]{1,32}$")]
RuleTexts = Annotated[
    list[Annotated[str, Field(max_length=MAX_RULE_CHARS)]], Field(max_length=MAX_RULES)
]


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ChatIn(_Body):
    name: str = Field(..., min_length=1, max_length=MAX_NAME)
    rules: RuleTexts = []
    usernames: list[Username] = Field([], max_length=MAX_INVITED_AT_ONCE)
    announce: bool = False  # an announcement chat: named posters, replies in threads


class NameIn(_Body):
    name: str = Field(..., min_length=1, max_length=MAX_NAME)


class RulesIn(_Body):
    rules: RuleTexts


class ForkIn(NameIn):
    include_admins: bool = False


class MySettingsIn(_Body):
    show_receipts: bool
    notify: Literal["all", "mentions", "none"]


class PeopleIn(_Body):
    usernames: list[Username] = Field(..., min_length=1, max_length=MAX_INVITED_AT_ONCE)


class LinkIn(_Body):
    max_uses: int = Field(25, ge=1, le=MAX_LINK_USES)


class JoinIn(_Body):
    """Joining means accepting the rules you were shown."""

    rules_version: int
    share_history: bool = False


class RuleIn(_Body):
    rule: RuleRef


class MuteIn(RuleIn):
    username: Username
    hours: Literal[1, 8, 24, 72, 168]


class BanIn(RuleIn):
    username: Username
    days: Literal[0, 1, 7, 30] = 7
    permanent: bool = False


class RoleIn(_Body):
    role: Literal["owner", "admin", "member"]


class ReactionIn(_Body):
    emoji: str = Field(..., min_length=1, max_length=16)
    on: bool


class VoteIn(_Body):
    kind: Literal["overturn_ban", "remove_admin"]
    username: Username


class BallotIn(_Body):
    yes: bool


class ReasonIn(_Body):
    reason: str = Field(..., min_length=1, max_length=500)


class Rule(FrozenModel):
    id: str
    text: str


class ChatSummary(FrozenModel):
    id: int
    name: str
    member_count: int
    unread: int
    notify: str
    last_message_at: int | None
    last_message: str | None


class Preview(FrozenModel):
    chat_id: int
    name: str
    member_count: int
    rules: list[Rule]
    rules_version: int
    has_someone_i_blocked: bool
    already_in: bool


class Invitation(Preview):
    id: int
    kind: str
    invited_by: str


class ChatsResponse(FrozenModel):
    chats: list[ChatSummary]
    invitations: list[Invitation]


class EndedChat(FrozenModel):
    id: int
    name: str
    ended_at: int
    gone_at: int


class EndedChatsResponse(FrozenModel):
    chats: list[EndedChat]


class Member(FrozenModel):
    username: str
    profile_picture_url: str | None
    role: str
    muted_until: int | None
    read_up_to: int | None
    poster: bool = False


class ChatOut(FrozenModel):
    id: int
    name: str
    my_username: str
    my_role: str
    rules: list[Rule]
    rules_version: int
    members: list[Member]
    muted_until: int | None
    mute_rule: str | None
    show_receipts: bool
    notify: str
    votes_open_to_members: bool
    older_messages_waiting: bool
    club_post_id: int | None = None  # a reading club: the post it's about
    kind: str = "group"  # or "announce"
    member_count: int = 0
    i_post: bool = False


class Reaction(FrozenModel):
    emoji: str
    count: int
    mine: bool
    usernames: list[str]


class Quote(FrozenModel):
    id: int
    username: str | None
    text: str | None


class MessageOut(FrozenModel):  # NOSONAR (S8978, see app/posts/schema.py)
    id: int
    kind: str
    state: str  # ok, deleted, removed, blocked
    from_before: bool
    username: str | None
    profile_picture_url: str | None
    mine: bool
    text: str | None
    image_url: str | None
    post: PostResponse | None
    removed_rule: str | None
    reply_to: Quote | None
    reactions: list[Reaction]
    mentions_me: bool
    created_at: int
    channel_id: int | None = None
    thread_of: int | None = None
    thread: "ThreadInfo | None" = None
    poll: "PollOut | None" = None
    event: "EventOut | None" = None
    game: "GameOut | None" = None


class ThreadInfo(FrozenModel):
    replies: int
    last_reply_at: int | None
    closed: bool
    closed_rule: str | None


class PollOut(FrozenModel):
    options: list[str]
    closes_at: int
    closed: bool
    cancelled: bool
    my_choice: int | None
    totals: list[int] | None  # only once closed (never while open)


class HostTotals(FrozenModel):
    going: int
    maybe: int


class EventOut(FrozenModel):
    title: str
    starts_at: int
    ends_at: int
    time_zone: str
    location: str | None
    changed_at: int | None
    change_note: str | None
    cancelled: bool
    over: bool
    my_answer: str | None
    reconfirm: bool
    host_totals: HostTotals | None  # the host only, once enough people answered


class MessagesResponse(FrozenModel):  # NOSONAR (S8978, see app/posts/schema.py)
    messages: list[MessageOut]
    has_more: bool


class SentResponse(FrozenModel):
    id: int


class InvitedResponse(FrozenModel):
    invited: list[str]


class Link(FrozenModel):
    id: int
    token: str
    expires_at: int
    max_uses: int
    uses: int


class LinksResponse(FrozenModel):
    links: list[Link]


class Ban(FrozenModel):
    id: int
    username: str
    rule: str
    expires_at: int | None
    awaiting_second_admin: bool


class BansResponse(FrozenModel):
    bans: list[Ban]


class Action(FrozenModel):
    id: int
    action: str
    actor: str | None
    target: str | None
    message_id: int | None
    rule: str | None
    detail: str | None
    created_at: int


class LogResponse(FrozenModel):
    actions: list[Action]


class Vote(FrozenModel):
    id: int
    kind: str
    target: str
    status: str
    closes_at: int
    yes: int | None
    no: int | None
    my_vote: bool | None
    can_vote: bool


class VotesResponse(FrozenModel):
    votes: list[Vote]


# ── Chat tools (slice 2) ─────────────────────────────────────────────


class ToolsIn(_Body):
    """Any tool left out keeps its current setting."""

    channels: bool | None = None
    threads: bool | None = None
    polls_events: bool | None = None
    pins: bool | None = None
    widgets: bool | None = None
    games: bool | None = None
    widgets_open: bool | None = None


class ChannelIn(_Body):
    name: str = Field(..., min_length=1, max_length=MAX_CHANNEL_NAME + 1)


class ArchiveIn(_Body):
    archived: bool


class SlowIn(_Body):
    """seconds 0 turns it off; hours None keeps it on until turned off."""

    seconds: Literal[0, 30, 120, 300, 900]
    hours: Literal[1, 8, 24] | None = 1
    rule: RuleRef | None = None


class PinIn(_Body):
    on: bool


class CloseThreadIn(_Body):
    """A rule closes the thread; null reopens it."""

    rule: RuleRef | None


class Tools(FrozenModel):
    channels: bool
    threads: bool
    polls_events: bool
    pins: bool
    widgets: bool = False
    games: bool = False
    widgets_open: bool = False


class ChannelOut(FrozenModel):
    id: int
    name: str
    archived: bool
    pins: int


class SlowModeOut(FrozenModel):
    channel_id: int  # 0: main chat
    seconds: int
    until: int | None
    rule: str
    my_next_send_at: int | None


class ToolsResponse(FrozenModel):
    tools: Tools
    channels: list[ChannelOut]
    main_pins: int
    slow_modes: list[SlowModeOut]


class CreatedResponse(FrozenModel):
    id: int


class PollIn(_Body):
    question: str = Field(..., min_length=1, max_length=MAX_POLL_TEXT)
    options: list[Annotated[str, Field(min_length=1, max_length=MAX_OPTION)]] = Field(
        ..., min_length=2, max_length=6
    )
    closes_at: int
    channel_id: int | None = Field(None, ge=0)


class BallotChoiceIn(_Body):
    choice: int | None = Field(None, ge=0, le=5)  # null takes your answer back


class EventIn(_Body):
    title: str = Field(..., min_length=1, max_length=MAX_EVENT_TITLE)
    starts_at: int
    ends_at: int
    time_zone: str = Field(..., min_length=1, max_length=64)
    location: str | None = Field(None, max_length=MAX_EVENT_PLACE)
    channel_id: int | None = Field(None, ge=0)


class EventChangeIn(_Body):
    starts_at: int
    ends_at: int
    location: str | None = Field(None, max_length=MAX_EVENT_PLACE)


class RsvpIn(_Body):
    answer: Literal["going", "maybe", "cant"] | None  # null clears it


class PosterIn(_Body):
    on: bool
    rule: str | None = Field(None, max_length=60)  # needed to take it away


class FoundMember(FrozenModel):
    username: str
    profile_picture_url: str | None
    role: str
    poster: bool
    muted_until: int | None


class MembersPage(FrozenModel):
    members: list[FoundMember]
    next: int | None


class AudienceOut(FrozenModel):
    chat: str
    members: int
    notified: int
    author: str
    replies: str


# ── Slice 3: widgets, one letter over, catch-up ──────────────────────


class WidgetIn(_Body):
    kind: Literal["list", "tally", "note"]
    name: str = Field(..., min_length=1, max_length=MAX_WIDGET_NAME + 20)


class WidgetRenameIn(_Body):
    name: str = Field(..., min_length=1, max_length=MAX_WIDGET_NAME + 20)


class WidgetEditIn(_Body):
    """One change: list add_item/set_item/remove_item, tally add_counter/bump/remove_counter,
    note set_text. Only the fields that change needs are read."""

    op: Literal["add_item", "set_item", "remove_item", "add_counter", "bump", "remove_counter", "set_text"]  # fmt: skip
    text: str | None = Field(None, max_length=MAX_NOTE + 100)
    item_id: str | None = Field(None, max_length=12)
    rev: int | None = None
    done: bool | None = None
    label: str | None = Field(None, max_length=MAX_COUNTER_LABEL + 20)
    counter_id: str | None = Field(None, max_length=12)
    by: int | None = None
    version: int | None = None


class ListItemOut(FrozenModel):
    id: str
    text: str
    done: bool
    rev: int


class ListOut(FrozenModel):
    items: list[ListItemOut]


class CounterOut(FrozenModel):
    id: str
    label: str
    count: int


class TallyOut(FrozenModel):
    counters: list[CounterOut]


class NoteOut(FrozenModel):
    text: str


class WidgetOut(FrozenModel):
    id: int
    kind: str
    name: str
    version: int
    updated_by: str | None
    updated_at: int
    archived_at: int | None
    list: ListOut | None = None
    tally: TallyOut | None = None
    note: NoteOut | None = None


class WidgetsResponse(FrozenModel):
    widgets: list[WidgetOut]
    can_manage: bool


class GameIn(_Body):
    partner: str = Field(..., min_length=1, max_length=MAX_USERNAME_PATH_LEN)
    word: str = Field(..., min_length=1, max_length=20)


class MoveIn(_Body):
    word: str | None = Field(None, max_length=20)
    passing: bool = Field(False, alias="pass")

    model_config = ConfigDict(populate_by_name=True, extra="forbid")


class GameMoveOut(FrozenModel):
    by: str | None
    word: str | None
    at: int


class GameOut(FrozenModel):
    id: int
    players: list[str | None]
    status: str
    word: str
    moves: list[GameMoveOut]
    turn: str | None
    my_turn: bool
    ended_by: str | None


class AskedGameOut(FrozenModel):
    id: int
    by: str | None
    word: str
    created_at: int


class MyAskOut(FrozenModel):
    id: int
    partner: str | None
    status: str
    created_at: int


class GamesResponse(FrozenModel):
    asked_me: list[AskedGameOut]
    mine: list[MyAskOut]


class AskedResponse(FrozenModel):
    id: int
    status: str


class AcceptedResponse(FrozenModel):
    message_id: int


class DigestPin(FrozenModel):
    message_id: int
    username: str | None
    text: str


class DigestPoll(FrozenModel):
    message_id: int
    question: str | None
    closes_at: int
    closed: bool


class DigestEvent(FrozenModel):
    message_id: int
    title: str
    starts_at: int


class DigestThread(FrozenModel):
    root_id: int
    text: str
    replies: int


class Digest(FrozenModel):
    pins: list[DigestPin]
    polls: list[DigestPoll]
    events: list[DigestEvent]
    threads: list[DigestThread]


class CatchUpResponse(FrozenModel):
    unread: int
    digest: Digest | None
