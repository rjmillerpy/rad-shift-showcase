"""Sending, reading, reacting to and deleting messages."""

import re
import unicodedata
from typing import Any

from fastapi import HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.auth.models import User
from app.blocks.service import blocked_either_way
from app.notifications.service import notify
from app.posts.models import PostModel
from app.posts.serializer import build_post_responses, by_active_authors
from app.profile.service import store_public_image
from app.realtime.bus import publish

from .access import active_members, can_see, now, segments, tell_chat, until_text, visible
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
from .models import GroupChat, GroupMember, GroupMessage, GroupReaction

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


def send(
    me: User,
    chat: GroupChat,
    member: GroupMember,
    text: str | None,
    image: UploadFile | None,
    post_id: int | None,
    reply_to: int | None,
    db: Session,
) -> GroupMessage:
    if member.muted_until is not None and member.muted_until > now():
        raise HTTPException(
            status_code=403,
            detail=f"You're muted here {until_text(member.muted_until)}. The rule: {member.mute_rule}",
        )
    text = (text or "").strip() or None
    if text is None and image is None and post_id is None:
        raise HTTPException(status_code=400, detail="Write something, or add a picture or a post")
    if text is not None and len(text) > MAX_TEXT:
        raise HTTPException(status_code=400, detail=f"Up to {MAX_TEXT} characters")
    if post_id is not None:
        _check_post(post_id, db)
    quoted = seen_message(chat, member, reply_to, db) if reply_to is not None else None
    message = GroupMessage(
        chat_id=chat.id,
        sender_id=me.id,
        kind=KIND_POST if post_id is not None else KIND_TEXT,
        text=text,
        image_url=_store_image(me, image) if image is not None else None,
        post_id=post_id,
        reply_to=quoted.id if quoted is not None else None,
        created_at=now(),
    )
    db.add(message)
    db.flush()
    chat.last_message_at = message.created_at
    member.last_read_id = message.id
    _notify_mentions(me, chat, text or "", quoted, db)
    tell_chat(chat.id, db)
    db.commit()
    return message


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


def page(
    me: User, chat: GroupChat, member: GroupMember, before: int | None, db: Session
) -> tuple[list[dict], bool]:
    """Newest messages (or those before `before`), oldest first; opening the newest marks them read."""
    query = db.query(GroupMessage).filter(visible(segments(chat, member, db)))
    if before is not None:
        query = query.filter(GroupMessage.id < before)
    rows = query.order_by(GroupMessage.id.desc()).limit(PAGE + 1).all()
    has_more = len(rows) > PAGE
    rows = rows[:PAGE]
    if before is None and rows and rows[0].id > member.last_read_id:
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
                "created_at": m.created_at,
            }
        )
    return out
