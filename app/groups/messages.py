"""Sending, reading, reacting to and deleting messages."""

import re
import unicodedata
from typing import Any

from fastapi import HTTPException, UploadFile
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.auth.models import User
from app.blocks.service import blocked_either_way
from app.notifications.service import notify
from app.posts.models import PostModel
from app.posts.serializer import build_post_responses, by_active_authors
from app.profile.service import store_public_image
from app.realtime.bus import publish

from .access import active_members, can_see, now, segments, tell_chat, until_text, visible
from .announce import check_reply, is_announce, need_poster
from .constants import (
    IMAGE_S3_KEY_PREFIX,
    KIND_POST,
    KIND_TEXT,
    MAX_IMAGE_BYTES,
    MAX_REACTIONS_PER_MESSAGE,
    MAX_TEXT,
    MESSAGE_NOT_FOUND,
    PAGE,
)
from .game_out import games_for
from .gathering_out import extras
from .models import GroupChat, GroupMember, GroupMessage, GroupReaction, GroupThread
from .tools import check_slow, counted_reply, need_tool, thread_root, threads_for, writable_channel

QUOTE_CHARS = 120
_EMOJI_CATEGORIES = {"So", "Sk", "Mn", "Me", "Cf"}


def is_emoji(text: str) -> bool:
    categories = [unicodedata.category(c) for c in text]
    return 0 < len(text) <= 16 and "So" in categories and set(categories) <= _EMOJI_CATEGORIES


def _store_image(me: User, image: UploadFile) -> str:
    if (image.size or 0) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=400, detail="Pictures can be up to 10 MB")
    ok, url_or_error = store_public_image(me, image, IMAGE_S3_KEY_PREFIX, unguessable=True)
    if not ok:
        raise HTTPException(status_code=400, detail=url_or_error)
    return url_or_error


def _check_post(post_id: int, db: Session) -> None:
    found = (
        by_active_authors(db.query(PostModel))
        .filter(PostModel.id == post_id, PostModel.is_draft.is_(False))
        .first()
    )
    if found is None:
        raise HTTPException(status_code=404, detail="Post not found")


def check_muted(member: GroupMember) -> None:
    if member.muted_until is not None and member.muted_until > now():
        raise HTTPException(
            status_code=403,
            detail=f"You're muted here {until_text(member.muted_until)}. The rule: {member.mute_rule}",
        )


def send(
    me: User,
    chat: GroupChat,
    member: GroupMember,
    text: str | None,
    image: UploadFile | None,
    post_id: int | None,
    reply_to: int | None,
    db: Session,
    channel_id: int | None = None,
    thread_of: int | None = None,
) -> GroupMessage:
    check_muted(member)
    text = (text or "").strip() or None
    if text is None and image is None and post_id is None:
        raise HTTPException(status_code=400, detail="Write something, or add a picture or a post")
    if text is not None and len(text) > MAX_TEXT:
        raise HTTPException(status_code=400, detail=f"Up to {MAX_TEXT} characters")
    if post_id is not None:
        _check_post(post_id, db)
    if thread_of is None:
        need_poster(chat, me, db)
    root = _thread_for_reply(chat, member, thread_of, db) if thread_of is not None else None
    channel = root.channel_id if root is not None else writable_channel(chat, channel_id, db)
    check_slow(chat.id, int(me.id), channel, db)
    quoted = seen_message(chat, member, reply_to, db) if reply_to is not None else None
    if quoted is not None and quoted.thread_of != (root.id if root is not None else None):
        quoted = None  # a quote stays within its own conversation
    message = GroupMessage(
        chat_id=chat.id,
        sender_id=me.id,
        kind=KIND_POST if post_id is not None else KIND_TEXT,
        text=text,
        image_url=_store_image(me, image) if image is not None else None,
        post_id=post_id,
        reply_to=quoted.id if quoted is not None else None,
        created_at=now(),
        channel_id=channel,
        thread_of=root.id if root is not None else None,
    )
    db.add(message)
    db.flush()
    if root is not None:
        counted_reply(root, db)
    chat.last_message_at = message.created_at
    member.last_read_id = message.id
    _notify_mentions(me, chat, text or "", quoted, db)
    tell_chat(chat.id, db)
    db.commit()
    return message


def _thread_for_reply(
    chat: GroupChat, member: GroupMember, root_id: int, db: Session
) -> GroupMessage:
    if not is_announce(chat):  # there a poster opening the thread is the switch
        need_tool(chat.id, "threads", db)
    root = thread_root(chat, member, root_id, db)
    thread = db.get(GroupThread, root.id)
    check_reply(chat, thread)
    if thread is not None and thread.closed_at is not None:
        raise HTTPException(status_code=403, detail=f"This thread is closed. {thread.closed_rule}")
    if root.channel_id is not None:
        writable_channel(chat, root.channel_id, db)  # not in an archived channel
    return root


def mentions(text: str, username: str) -> bool:
    """Whether the text says @username, not as the start of a longer name."""
    pattern = rf"(?<![\w@])@{re.escape(username)}(?![\w-])"
    return re.search(pattern, text, re.IGNORECASE) is not None


def _notify_mentions(
    me: User, chat: GroupChat, text: str, quoted: GroupMessage | None, db: Session
) -> None:
    answered = quoted.sender_id if quoted is not None else None
    if "@" not in text and answered is None:
        return
    people = {m.user_id: m for m in active_members(chat.id, db)}
    users = db.query(User).filter(User.id.in_(people)).all()
    for them in users:
        wanted = people[int(them.id)].notify != "none"
        if wanted and (them.id == answered or mentions(text, str(them.username))):
            notify(db, int(them.id), me, "chat_mention", group_chat_id=chat.id)


def seen_message(
    chat: GroupChat, member: GroupMember, message_id: int, db: Session
) -> GroupMessage:
    """A message this member can read, or 404."""
    message = db.get(GroupMessage, message_id)
    if message is None or not can_see(segments(chat, member, db), message):
        raise HTTPException(status_code=404, detail=MESSAGE_NOT_FOUND)
    return message


def delete_own(
    me: User, chat: GroupChat, member: GroupMember, message_id: int, db: Session
) -> None:
    message = seen_message(chat, member, message_id, db)
    if message.sender_id != me.id:
        raise HTTPException(status_code=403, detail="You can delete only your own messages")
    if message.deleted_at is None:
        message.deleted_at = now()
        tell_chat(chat.id, db)
        db.commit()


def react(
    me: User, chat: GroupChat, member: GroupMember, message_id: int, emoji: str, on: bool, db: Session
) -> None:  # fmt: skip
    message = seen_message(chat, member, message_id, db)
    if (
        message.chat_id != chat.id
        or message.deleted_at
        or message.removed_at
        or not message.sender_id
    ):
        raise HTTPException(status_code=400, detail="You can't react to that message")
    mine = db.query(GroupReaction).filter_by(message_id=message.id, user_id=me.id, emoji=emoji)
    if not on:
        mine.delete(synchronize_session=False)
    elif mine.first() is None:
        if not is_emoji(emoji):
            raise HTTPException(status_code=400, detail="Pick one emoji")
        kinds = {e for (e,) in db.query(GroupReaction.emoji).filter_by(message_id=message.id)}
        if emoji not in kinds and len(kinds) >= MAX_REACTIONS_PER_MESSAGE:
            raise HTTPException(
                status_code=400, detail="That message has every reaction it can hold"
            )
        db.add(GroupReaction(message_id=message.id, user_id=me.id, emoji=emoji))
    tell_chat(chat.id, db)
    db.commit()


def _where(chat: GroupChat, channel_id: int | None, thread_of: int | None) -> Any:
    """Main chat, one channel, or one thread. History from before a fork reads as main chat."""
    if thread_of is not None:
        return GroupMessage.thread_of == thread_of
    top = GroupMessage.thread_of.is_(None)
    if channel_id:
        return and_(top, GroupMessage.channel_id == channel_id, GroupMessage.chat_id == chat.id)
    return and_(top, or_(GroupMessage.channel_id.is_(None), GroupMessage.chat_id != chat.id))


def page(
    me: User, chat: GroupChat, member: GroupMember, before: int | None, db: Session,
    channel_id: int | None = None, thread_of: int | None = None,
) -> tuple[list[dict], bool]:  # fmt: skip
    """Newest messages (or those before `before`), oldest first; opening the newest marks them read."""
    if thread_of is not None:
        thread_root(chat, member, thread_of, db)
    query = db.query(GroupMessage).filter(
        visible(segments(chat, member, db)), _where(chat, channel_id, thread_of)
    )
    if before is not None:
        query = query.filter(GroupMessage.id < before)
    rows = query.order_by(GroupMessage.id.desc()).limit(PAGE + 1).all()
    has_more = len(rows) > PAGE
    rows = rows[:PAGE]
    if before is None and thread_of is None and rows and rows[0].id > member.last_read_id:
        member.last_read_id = rows[0].id
        if member.show_receipts:
            tell_chat(chat.id, db)
        # My own unread counts, on this device and any other.
        publish(db, [int(me.id)], {"type": "group_read", "chat_id": chat.id})
        db.commit()
    return messages_out(me, chat, list(reversed(rows)), db), has_more


def _state(message: GroupMessage, hidden: set[int]) -> str:
    if message.removed_at is not None:
        return "removed"
    if message.deleted_at is not None:
        return "deleted"
    return "blocked" if message.sender_id in hidden else "ok"


def _posts(me: User, rows: list[GroupMessage], db: Session) -> dict[int, Any]:
    ids = {m.post_id for m in rows if m.post_id is not None}
    if not ids:
        return {}
    posts = (
        by_active_authors(db.query(PostModel))
        .filter(PostModel.id.in_(ids), PostModel.is_draft.is_(False))
        .all()
    )
    return {p.id: p for p in build_post_responses(posts, me, db)}


def _reactions(me: User, ids: list[int], hidden: set[int], db: Session) -> dict[int, list[dict]]:
    rows: list[Any] = (
        db.query(GroupReaction, User.username)
        .join(User, User.id == GroupReaction.user_id)
        .filter(GroupReaction.message_id.in_(ids))
        .order_by(GroupReaction.id)
        .all()
    )
    grouped: dict[int, dict[str, dict]] = {}
    for reaction, name in rows:
        if reaction.user_id in hidden:
            continue
        entry = grouped.setdefault(reaction.message_id, {}).setdefault(
            reaction.emoji, {"emoji": reaction.emoji, "count": 0, "mine": False, "usernames": []}
        )
        entry["count"] += 1
        entry["mine"] = entry["mine"] or reaction.user_id == me.id
        if len(entry["usernames"]) < 10:
            entry["usernames"].append(name)
    return {message_id: list(by_emoji.values()) for message_id, by_emoji in grouped.items()}


def messages_out(
    me: User, chat: GroupChat, rows: list[GroupMessage], db: Session
) -> list[dict[str, Any]]:
    hidden = blocked_either_way(int(me.id), db)
    quoted_ids = {m.reply_to for m in rows if m.reply_to is not None}
    quoted = {m.id: m for m in db.query(GroupMessage).filter(GroupMessage.id.in_(quoted_ids)).all()}
    people = {m.sender_id for m in [*rows, *quoted.values()] if m.sender_id is not None}
    users = {int(u.id): u for u in db.query(User).filter(User.id.in_(people)).all()}
    posts = _posts(me, [m for m in rows if _state(m, hidden) == "ok"], db)
    reactions = _reactions(me, [m.id for m in rows], hidden, db)
    threads = threads_for([m.id for m in rows if m.thread_of is None], db)
    more = extras(int(me.id), [m for m in rows if _state(m, hidden) == "ok"], db)
    games = games_for(int(me.id), [m for m in rows if _state(m, hidden) == "ok"], db)

    def quote(message_id: int | None) -> dict | None:
        original = quoted.get(message_id or 0)
        if original is None:
            return None
        sender = users.get(original.sender_id or 0)
        shown = _state(original, hidden) == "ok"
        words = original.text or ("a post" if original.kind == KIND_POST else "a picture")
        return {
            "id": original.id,
            "username": sender.username if sender and shown else None,
            "text": words[:QUOTE_CHARS] if shown else None,
        }

    out = []
    for m in rows:
        state, sender = _state(m, hidden), users.get(m.sender_id or 0)
        shown = state == "ok"
        out.append(
            {
                "id": m.id,
                "kind": m.kind,
                "state": state,
                # From the chat this one was forked from: read-only here.
                "from_before": m.chat_id != chat.id,
                "username": sender.username if sender and state != "blocked" else None,
                "profile_picture_url": sender.profile_picture_url if sender and shown else None,
                "mine": m.sender_id == me.id,
                "text": m.text if shown else None,
                "image_url": m.image_url if shown else None,
                "post": posts.get(m.post_id or 0) if shown else None,
                "removed_rule": m.removed_rule if state == "removed" else None,
                "reply_to": quote(m.reply_to) if shown else None,
                "reactions": reactions.get(m.id, []) if shown else [],
                "mentions_me": shown and mentions(m.text or "", str(me.username)),
                "channel_id": m.channel_id if m.chat_id == chat.id else None,
                "thread_of": m.thread_of,
                "thread": threads.get(m.id),
                "poll": more.get(m.id, {}).get("poll") if shown else None,
                "event": more.get(m.id, {}).get("event") if shown else None,
                "game": games.get(m.id) if shown else None,
                "created_at": m.created_at,
            }
        )
    return out
