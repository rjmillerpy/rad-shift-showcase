"""Reading clubs: a few people reading the same post, with a thread. A club is
a small group chat tied to the post (GroupChat.club_post_id), so it gets the
chats' rules, invite links, moderation and blocking as they are."""

from collections import defaultdict
from typing import Any

from sqlalchemy.orm import Session

from app.auth.models import User
from app.groups.chats import create_chat
from app.groups.constants import ACTIVE
from app.groups.models import GroupChat, GroupMember
from app.posts.lookup import published_post_or_404

from .constants import CLUB_NAME_CHARS, CLUB_NAME_PREFIX, CLUBS_SHOWN, MEMBERS_SHOWN
from .excerpts import excerpt
from .schema import ClubResponse


def start_club(me: User, post_id: int, db: Session) -> ClubResponse:
    """A new club about the post, with me in it. Invite people with the chat's
    own invite links."""
    post = published_post_or_404(post_id, db)
    post_id = int(post.id)
    name = CLUB_NAME_PREFIX + excerpt(str(post.text), CLUB_NAME_CHARS)
    chat = create_chat(me, name, [], [], db, club_post_id=post_id)
    return my_clubs(me, db, post_id=post_id, chat_ids={chat.id})[0]


def _members(chat_ids: list[int], db: Session) -> dict[int, list[str]]:
    """Each chat's active members' usernames, earliest first, in one query."""
    # Any: User is a classic Column model, so mypy can't type this row (as in app/groups/chats.py).
    query: Any = (
        db.query(GroupMember.chat_id, User.username)
        .join(User, User.id == GroupMember.user_id)
        .filter(GroupMember.chat_id.in_(chat_ids), GroupMember.status == ACTIVE)
        .order_by(GroupMember.joined_at)
    )
    members: dict[int, list[str]] = defaultdict(list)
    for row in query.all():
        members[int(row[0])].append(str(row[1]))
    return members


def my_clubs(
    me: User, db: Session, post_id: int | None = None, chat_ids: set[int] | None = None
) -> list[ClubResponse]:
    """The live clubs I'm in, newest activity first; optionally only those
    about one post."""
    query = (
        db.query(GroupChat)
        .join(GroupMember, GroupMember.chat_id == GroupChat.id)
        .filter(
            GroupMember.user_id == int(me.id),
            GroupMember.status == ACTIVE,
            GroupChat.club_post_id.is_not(None),
            GroupChat.ended_at.is_(None),
        )
    )
    if post_id is not None:
        query = query.filter(GroupChat.club_post_id == post_id)
    if chat_ids is not None:
        query = query.filter(GroupChat.id.in_(chat_ids))
    chats = (
        query.order_by(GroupChat.last_message_at.desc().nulls_last(), GroupChat.id.desc())
        .limit(CLUBS_SHOWN)
        .all()
    )
    members = _members([chat.id for chat in chats], db)
    return [
        ClubResponse(
            chat_id=chat.id,
            post_id=chat.club_post_id or 0,
            title=chat.name,
            member_count=len(members[chat.id]),
            members=members[chat.id][:MEMBERS_SHOWN],
            last_message_at=chat.last_message_at,
        )
        for chat in chats
    ]
