"""Group chat request and response shapes."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.common.schema import FrozenModel
from app.posts.schema import PostResponse
from app.profile.constants import MAX_USERNAME_PATH_LEN

from .constants import MAX_INVITED_AT_ONCE, MAX_LINK_USES, MAX_NAME, MAX_RULE_CHARS, MAX_RULES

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
