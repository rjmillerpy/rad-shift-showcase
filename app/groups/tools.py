"""Optional chat tools (slice 2): channels, threads, slow mode and pins.

A chat looks exactly as before until an owner or admin turns a tool on. Every
admin action here names a rule where it limits people, goes in the mod log and
is undoable: channels are archived (never deleted), slow modes expire by
default, closed threads stay readable.
"""

from typing import Any

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.auth.models import User
from app.notifications.service import give_notice

from .access import latest_message_id, log_action, need_admin, now, segments, tell_chat, visible
from .constants import (
    ARCHIVED,
    CHANNEL_GONE,
    KIND_ANNOUNCE,
    MAIN,
    MAX_CHANNEL_NAME,
    MAX_CHANNELS,
    MAX_PINS,
    MESSAGE_NOT_FOUND,
    NOT_HERE,
    TOOL_OFF,
)
from .models import (
    GroupChannel,
    GroupChat,
    GroupMember,
    GroupMessage,
    GroupPin,
    GroupSlowMode,
    GroupThread,
    GroupTools,
)
from .rules import cite

TOOLS = ("channels", "threads", "polls_events", "pins", "widgets", "games", "widgets_open")
HOUR = 3_600


# ── Switches ─────────────────────────────────────────────────────────


def tools_of(chat_id: int, db: Session) -> GroupTools:
    """The chat's switches; all off when none were ever set (not stored)."""
    found = db.get(GroupTools, chat_id)
    return found or GroupTools(chat_id=chat_id, **dict.fromkeys(TOOLS, False))


def need_tool(chat_id: int, tool: str, db: Session) -> None:
    if not getattr(tools_of(chat_id, db), tool):
        raise HTTPException(status_code=403, detail=TOOL_OFF)


def _tool_words(tool: str) -> str:
    return "widgets open to everyone" if tool == "widgets_open" else tool.replace("_", " and ")


def set_tools(me: User, chat: GroupChat, member: GroupMember, wanted: dict[str, bool], db: Session) -> None:  # fmt: skip
    need_admin(member)
    current = tools_of(chat.id, db)
    # Left out means unchanged, so an older client can't switch newer tools off.
    wanted = {t: bool(getattr(current, t)) if wanted.get(t) is None else wanted[t] for t in TOOLS}
    if wanted["channels"] and chat.kind == KIND_ANNOUNCE:
        raise HTTPException(status_code=400, detail=NOT_HERE)
    row = db.get(GroupTools, chat.id)
    if row is None:
        row = tools_of(chat.id, db)
        db.add(row)
    if not wanted["channels"] and _open_channels(chat.id, db):
        raise HTTPException(status_code=400, detail="Archive the channels before turning them off")
    changed = [t for t in TOOLS if bool(getattr(row, t)) != wanted[t]]
    if not changed:
        return
    for tool in changed:
        setattr(row, tool, wanted[tool])
    detail = ", ".join(f"{_tool_words(t)} {'on' if wanted[t] else 'off'}" for t in changed)
    log_action(chat.id, int(me.id), "tools", db, detail=detail[:200])
    tell_chat(chat.id, db)
    db.commit()


# ── Channels ─────────────────────────────────────────────────────────


def _open_channels(chat_id: int, db: Session) -> list[GroupChannel]:
    return (
        db.query(GroupChannel)
        .filter(GroupChannel.chat_id == chat_id, GroupChannel.archived_at.is_(None))
        .order_by(GroupChannel.position, GroupChannel.id)
        .all()
    )


def channel_of(chat: GroupChat, channel_id: int, db: Session) -> GroupChannel:
    found = db.query(GroupChannel).filter_by(id=channel_id, chat_id=chat.id).first()
    if found is None:
        raise HTTPException(status_code=404, detail=CHANNEL_GONE)
    return found


def writable_channel(chat: GroupChat, channel_id: int | None, db: Session) -> int | None:
    """The channel a new message may go to (None: main chat)."""
    if channel_id is None or channel_id == MAIN:
        return None
    need_tool(chat.id, "channels", db)
    channel = channel_of(chat, channel_id, db)
    if channel.archived_at is not None:
        raise HTTPException(status_code=403, detail=ARCHIVED)
    return int(channel.id)


def _clean(name: str) -> str:
    name = " ".join(name.split()).lower().lstrip("#")
    if not name or len(name) > MAX_CHANNEL_NAME:
        raise HTTPException(
            status_code=400, detail=f"Name it in 1 to {MAX_CHANNEL_NAME} characters"
        )
    if name == "main chat":
        raise HTTPException(status_code=400, detail="Main chat is already there")
    return name


def _name_free(chat_id: int, name: str, db: Session, but: int = 0) -> None:
    taken = any(c.name == name and c.id != but for c in _open_channels(chat_id, db))
    if taken:
        raise HTTPException(status_code=409, detail="There's already a channel with that name")


def add_channel(me: User, chat: GroupChat, member: GroupMember, name: str, db: Session) -> GroupChannel:  # fmt: skip
    need_admin(member)
    need_tool(chat.id, "channels", db)
    name = _clean(name)
    current = _open_channels(chat.id, db)
    if len(current) >= MAX_CHANNELS:
        raise HTTPException(
            status_code=400, detail=f"A chat can have up to {MAX_CHANNELS} open channels"
        )
    _name_free(chat.id, name, db)
    last = db.query(func.max(GroupChannel.position)).filter_by(chat_id=chat.id).scalar()
    channel = GroupChannel(
        chat_id=chat.id, name=name, position=(last or 0) + 1, created_by=me.id, created_at=now()
    )
    db.add(channel)
    log_action(chat.id, int(me.id), "add_channel", db, detail=name)
    tell_chat(chat.id, db)
    db.commit()
    return channel


def rename_channel(me: User, chat: GroupChat, member: GroupMember, channel_id: int, name: str, db: Session) -> None:  # fmt: skip
    need_admin(member)
    channel = channel_of(chat, channel_id, db)
    name = _clean(name)
    if name == channel.name:
        return
    _name_free(chat.id, name, db, but=int(channel.id))
    log_action(chat.id, int(me.id), "rename_channel", db, detail=f"{channel.name} → {name}"[:200])
    channel.name = name
    tell_chat(chat.id, db)
    db.commit()


def archive_channel(me: User, chat: GroupChat, member: GroupMember, channel_id: int, archive: bool, db: Session) -> None:  # fmt: skip
    need_admin(member)
    channel = channel_of(chat, channel_id, db)
    if (channel.archived_at is not None) == archive:
        return
    if not archive:
        need_tool(chat.id, "channels", db)
        if len(_open_channels(chat.id, db)) >= MAX_CHANNELS:
            raise HTTPException(
                status_code=400, detail=f"A chat can have up to {MAX_CHANNELS} open channels"
            )
        _name_free(chat.id, channel.name, db, but=int(channel.id))
    channel.archived_at = now() if archive else None
    log_action(
        chat.id,
        int(me.id),
        "archive_channel" if archive else "restore_channel",
        db,
        detail=channel.name,
    )
    tell_chat(chat.id, db)
    db.commit()


# ── Slow mode ────────────────────────────────────────────────────────


def _slow(chat_id: int, key: int, db: Session) -> GroupSlowMode | None:
    row = db.query(GroupSlowMode).filter_by(chat_id=chat_id, channel_key=key).first()
    if row is None or row.seconds <= 0 or (row.until is not None and row.until <= now()):
        return None
    return row


def set_slow(
    me: User, chat: GroupChat, member: GroupMember, key: int, seconds: int,
    hours: int | None, rule: str | None, db: Session,
) -> None:  # fmt: skip
    """Slow mode for main chat (key 0) or a channel. Equal for everyone, admins too."""
    need_admin(member)
    if key != MAIN:
        channel_of(chat, key, db)
    row = (
        db.query(GroupSlowMode)
        .filter_by(chat_id=chat.id, channel_key=key)
        .with_for_update()
        .first()
    )
    if seconds == 0:
        if row is None:
            return
        db.delete(row)
        log_action(chat.id, int(me.id), "slow_mode_off", db, detail=_where(chat, key, db))
    else:
        if rule is None:
            raise HTTPException(status_code=400, detail="Name the rule slow mode is for")
        words = cite(chat, rule, latest_message_id(chat.id, db) + 1, db)
        if row is None:
            row = GroupSlowMode(chat_id=chat.id, channel_key=key)
            db.add(row)
        row.seconds, row.rule, row.set_by = seconds, words, me.id
        row.until = now() + hours * HOUR if hours is not None else None
        detail = f"{_where(chat, key, db)}: one message every {_wait_words(seconds)}"
        log_action(chat.id, int(me.id), "slow_mode", db, rule=words, detail=detail[:200])
    tell_chat(chat.id, db)
    db.commit()


def _where(chat: GroupChat, key: int, db: Session) -> str:
    return "main chat" if key == MAIN else "#" + channel_of(chat, key, db).name


def _wait_words(seconds: int) -> str:
    return f"{seconds} seconds" if seconds < 60 else f"{seconds // 60} minutes"


def _last_sent(chat_id: int, user_id: int, channel_id: int | None, db: Session) -> int | None:
    channel = (
        GroupMessage.channel_id.is_(None)
        if channel_id is None
        else GroupMessage.channel_id == channel_id
    )
    return (
        db.query(func.max(GroupMessage.created_at))
        .filter(GroupMessage.chat_id == chat_id, GroupMessage.sender_id == user_id, channel)
        .scalar()
    )


def next_send_at(chat_id: int, user_id: int, channel_id: int | None, db: Session) -> int | None:
    """When this person may send again here under slow mode (None: now)."""
    row = _slow(chat_id, channel_id or MAIN, db)
    if row is None:
        return None
    last = _last_sent(chat_id, user_id, channel_id, db)
    if last is None or last + row.seconds <= now():
        return None
    return last + row.seconds


def check_slow(chat_id: int, user_id: int, channel_id: int | None, db: Session) -> None:
    ready = next_send_at(chat_id, user_id, channel_id, db)
    if ready is not None:
        raise HTTPException(
            status_code=429,
            detail="Slow mode is on here. Your message is still in the box: send it again a little later",
            headers={"X-Next-Send-At": str(ready)},
        )


# ── Pins ─────────────────────────────────────────────────────────────


def _live_message(
    chat: GroupChat, member: GroupMember, message_id: int, db: Session
) -> GroupMessage:
    message = db.get(GroupMessage, message_id)
    ok = (
        message is not None
        and message.chat_id == chat.id
        and message.sender_id is not None
        and message.deleted_at is None
        and message.removed_at is None
        and db.query(GroupMessage.id)
        .filter(GroupMessage.id == message_id, visible(segments(chat, member, db)))
        .first()
    )
    if not ok or message is None:
        raise HTTPException(status_code=404, detail=MESSAGE_NOT_FOUND)
    return message


def pin(me: User, chat: GroupChat, member: GroupMember, message_id: int, on: bool, db: Session) -> None:  # fmt: skip
    need_admin(member)
    need_tool(chat.id, "pins", db)
    existing = db.query(GroupPin).filter_by(message_id=message_id, chat_id=chat.id).first()
    if not on:
        if existing is not None:
            db.delete(existing)
            log_action(chat.id, int(me.id), "unpin", db, message_id=message_id)
            tell_chat(chat.id, db)
            db.commit()
        return
    if existing is not None:
        return
    message = _live_message(chat, member, message_id, db)
    db.query(GroupChat).filter_by(id=chat.id).with_for_update().first()  # one pinner at a time
    channel = GroupMessage.channel_id
    same = channel.is_(None) if message.channel_id is None else channel == message.channel_id
    count = (
        db.query(func.count(GroupPin.id))
        .join(GroupMessage, GroupMessage.id == GroupPin.message_id)
        .filter(GroupPin.chat_id == chat.id, same)
        .scalar()
    )
    if count >= MAX_PINS:
        raise HTTPException(
            status_code=409, detail=f"{MAX_PINS} messages are pinned here: unpin one first"
        )
    db.add(GroupPin(chat_id=chat.id, message_id=message.id, pinned_by=me.id, created_at=now()))
    log_action(
        chat.id, int(me.id), "pin", db, message_id=message.id, target_user_id=message.sender_id
    )
    tell_chat(chat.id, db)
    db.commit()


def pinned(chat: GroupChat, member: GroupMember, channel_id: int | None, db: Session) -> list[GroupMessage]:  # fmt: skip
    """Pinned messages here this member can read, newest pin first."""
    channel = GroupMessage.channel_id
    same = channel.is_(None) if channel_id is None else channel == channel_id
    return (
        db.query(GroupMessage)
        .join(GroupPin, GroupPin.message_id == GroupMessage.id)
        .filter(
            GroupPin.chat_id == chat.id,
            same,
            visible(segments(chat, member, db)),
            GroupMessage.deleted_at.is_(None),
            GroupMessage.removed_at.is_(None),
        )  # fmt: skip
        .order_by(GroupPin.id.desc())
        .all()
    )


# ── Threads ──────────────────────────────────────────────────────────


def thread_root(chat: GroupChat, member: GroupMember, root_id: int, db: Session) -> GroupMessage:
    """A message that can hold a thread: top-level, from a person, in this chat."""
    root = db.get(GroupMessage, root_id)
    if (
        root is None
        or root.chat_id != chat.id
        or root.sender_id is None
        or root.thread_of is not None
        or not db.query(GroupMessage.id)
        .filter(GroupMessage.id == root_id, visible(segments(chat, member, db)))
        .first()
    ):
        raise HTTPException(status_code=404, detail=MESSAGE_NOT_FOUND)
    return root


def counted_reply(root: GroupMessage, db: Session) -> None:
    """Start the thread on its first reply, or count one more (row locked)."""
    thread = db.query(GroupThread).filter_by(root_id=root.id).with_for_update().first()
    if thread is None:
        thread = GroupThread(root_id=root.id, chat_id=root.chat_id, replies=0)
        db.add(thread)
    thread.replies = (thread.replies or 0) + 1
    thread.last_reply_at = now()


def close_thread(me: User, chat: GroupChat, member: GroupMember, root_id: int, rule: str | None, db: Session) -> None:  # fmt: skip
    """Close (with a rule) or reopen (rule None) a thread; it stays readable either way."""
    need_admin(member)
    root = thread_root(chat, member, root_id, db)
    thread = db.query(GroupThread).filter_by(root_id=root.id).with_for_update().first()
    if thread is None:
        raise HTTPException(status_code=404, detail="That message has no thread yet")
    closing = rule is not None
    if (thread.closed_at is not None) == closing:
        return
    if closing:
        last = (
            db.query(func.max(GroupMessage.id)).filter(GroupMessage.thread_of == root.id).scalar()
        )
        words = cite(chat, rule or "", int(last or root.id), db)
        thread.closed_at, thread.closed_by, thread.closed_rule = now(), me.id, words
        log_action(chat.id, int(me.id), "close_thread", db, message_id=root.id, rule=words)
    else:
        thread.closed_at = thread.closed_by = thread.closed_rule = None
        log_action(chat.id, int(me.id), "reopen_thread", db, message_id=root.id)
    talkers = {
        int(s or 0)
        for (s,) in db.query(GroupMessage.sender_id)
        .filter(GroupMessage.thread_of == root.id, GroupMessage.sender_id.isnot(None))
        .distinct()
    } | {int(root.sender_id or 0)}
    for person in talkers - {int(me.id), 0}:
        give_notice(db, person, "chat_action", chat.id)
    tell_chat(chat.id, db)
    db.commit()


def threads_for(ids: list[int], db: Session) -> dict[int, dict[str, Any]]:
    rows = db.query(GroupThread).filter(GroupThread.root_id.in_(ids)).all() if ids else []
    return {
        int(t.root_id): {
            "replies": t.replies,
            "last_reply_at": t.last_reply_at,
            "closed": t.closed_at is not None,
            "closed_rule": t.closed_rule,
        }  # fmt: skip
        for t in rows
    }


# ── What the chat shows ──────────────────────────────────────────────


def overview(me: User, chat: GroupChat, member: GroupMember, db: Session) -> dict[str, Any]:
    """Switches, channels, slow modes and my own next-send times, for the chat screen."""
    tools = tools_of(chat.id, db)
    channels = (
        db.query(GroupChannel)
        .filter(GroupChannel.chat_id == chat.id)
        .order_by(GroupChannel.position, GroupChannel.id)
        .all()
    )
    slow = []
    for row in db.query(GroupSlowMode).filter_by(chat_id=chat.id).all():
        if _slow(chat.id, row.channel_key, db) is None:
            continue
        channel = None if row.channel_key == MAIN else row.channel_key
        slow.append({
            "channel_id": row.channel_key, "seconds": row.seconds, "until": row.until, "rule": row.rule,
            "my_next_send_at": next_send_at(chat.id, int(me.id), channel, db),
        })  # fmt: skip
    pin_counts = dict(
        db.query(func.coalesce(GroupMessage.channel_id, MAIN), func.count(GroupPin.id))
        .join(GroupMessage, GroupMessage.id == GroupPin.message_id)
        .filter(
            GroupPin.chat_id == chat.id,
            GroupMessage.deleted_at.is_(None),
            GroupMessage.removed_at.is_(None),
        )
        .group_by(func.coalesce(GroupMessage.channel_id, MAIN))
        .all()
    )
    return {
        "tools": {t: bool(getattr(tools, t)) for t in TOOLS},
        "channels": [
            {
                "id": c.id,
                "name": c.name,
                "archived": c.archived_at is not None,
                "pins": pin_counts.get(c.id, 0),
            }
            for c in channels
        ],
        "main_pins": pin_counts.get(MAIN, 0),
        "slow_modes": slow,
    }
