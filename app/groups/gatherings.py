"""Polls and events in group chats (slice 2, stage A2).

Polls are casual: secret ballots, one answer each that can change until the
poll closes, results only afterwards, no live totals or voter lists, and no
power over anyone (moderation votes live in votes.py and stay separate).
Events store one instant and the host's time zone; answers are private, and
the host sees going and maybe totals only once enough people have answered.
"""

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.auth.models import User
from app.notifications.service import notify

from .access import now, tell_chat
from .announce import need_poster
from .constants import (
    EVENT_MAX_AHEAD,
    EVENT_MAX_LENGTH,
    KIND_EVENT,
    KIND_POLL,
    MAX_EVENT_PLACE,
    MAX_EVENT_TITLE,
    MAX_OPTION,
    MAX_POLL_TEXT,
    MESSAGE_NOT_FOUND,
    POLL_MAX_SECONDS,
    POLL_OPTIONS,
    RSVP_ANSWERS,
)
from .messages import check_muted, seen_message
from .models import (
    GroupChat,
    GroupEvent,
    GroupMember,
    GroupMessage,
    GroupPoll,
    GroupPollBallot,
    GroupRsvp,
)
from .tools import check_slow, need_tool, writable_channel


def _words(text: str, most: int, what: str) -> str:
    text = " ".join(text.split())
    if not text or len(text) > most:
        raise HTTPException(status_code=400, detail=f"Give the {what} 1 to {most} characters")
    return text


def _post(me: User, chat: GroupChat, member: GroupMember, kind: str, text: str, channel_id: int | None, db: Session) -> GroupMessage:  # fmt: skip
    """The chat message a poll or event lives in: the same gates as any message."""
    need_tool(chat.id, "polls_events", db)
    check_muted(member)
    need_poster(chat, me, db)
    channel = writable_channel(chat, channel_id, db)
    check_slow(chat.id, int(me.id), channel, db)
    message = GroupMessage(
        chat_id=chat.id, sender_id=me.id, kind=kind, text=text, created_at=now(), channel_id=channel
    )
    db.add(message)
    db.flush()
    chat.last_message_at = message.created_at
    member.last_read_id = message.id
    return message


# ── Polls ────────────────────────────────────────────────────────────


def create_poll(
    me: User, chat: GroupChat, member: GroupMember, question: str, options: list[str],
    closes_at: int, channel_id: int | None, db: Session,
) -> GroupMessage:  # fmt: skip
    question = _words(question, MAX_POLL_TEXT, "question")
    cleaned = [_words(o, MAX_OPTION, "answers") for o in options]
    low, high = POLL_OPTIONS
    if not low <= len(cleaned) <= high:
        raise HTTPException(status_code=400, detail=f"A poll has {low} to {high} answers")
    if len({o.lower() for o in cleaned}) != len(cleaned):
        raise HTTPException(status_code=400, detail="Two answers say the same thing")
    if not now() + 60 <= closes_at <= now() + POLL_MAX_SECONDS:
        raise HTTPException(status_code=400, detail="A poll closes within seven days")
    message = _post(me, chat, member, KIND_POLL, question, channel_id, db)
    db.add(GroupPoll(message_id=message.id, chat_id=chat.id, options=cleaned, closes_at=closes_at))
    tell_chat(chat.id, db)
    db.commit()
    return message


def _poll(chat: GroupChat, member: GroupMember, message_id: int, db: Session) -> tuple[GroupMessage, GroupPoll]:  # fmt: skip
    message = seen_message(chat, member, message_id, db)
    poll = db.get(GroupPoll, message.id)
    if poll is None or message.chat_id != chat.id:
        raise HTTPException(status_code=404, detail=MESSAGE_NOT_FOUND)
    return message, poll


def _live(message: GroupMessage) -> bool:
    return message.deleted_at is None and message.removed_at is None


def vote(me: User, chat: GroupChat, member: GroupMember, message_id: int, choice: int | None, db: Session) -> None:  # fmt: skip
    """Answer, change the answer, or take it back (choice None) while the poll is open."""
    message, poll = _poll(chat, member, message_id, db)
    if not _live(message) or poll.cancelled_at is not None or poll.closes_at <= now():
        raise HTTPException(status_code=403, detail="This poll is closed")
    if choice is not None and not 0 <= choice < len(poll.options):
        raise HTTPException(status_code=400, detail="That isn't one of the answers")
    mine = db.query(GroupPollBallot).filter_by(poll_id=poll.message_id, user_id=me.id).first()
    if choice is None:
        if mine is not None:
            db.delete(mine)
    elif mine is None:
        db.add(GroupPollBallot(poll_id=poll.message_id, user_id=me.id, choice=choice))
    else:
        mine.choice = choice
    db.commit()  # nobody else is told: a ballot changes nothing anyone can see until the close


def cancel_poll(
    me: User, chat: GroupChat, member: GroupMember, message_id: int, db: Session
) -> None:
    message, poll = _poll(chat, member, message_id, db)
    if message.sender_id != me.id:
        raise HTTPException(status_code=403, detail="Only whoever asked can cancel a poll")
    if poll.cancelled_at is None and poll.closes_at > now():
        poll.cancelled_at = now()
        tell_chat(chat.id, db)
        db.commit()


# ── Events ───────────────────────────────────────────────────────────


def _zone(name: str) -> str:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        raise HTTPException(status_code=400, detail="That time zone isn't one we know") from None
    return name


def _times(starts_at: int, ends_at: int) -> None:
    if starts_at < now() - 3_600 or starts_at > now() + EVENT_MAX_AHEAD:
        raise HTTPException(status_code=400, detail="Pick a start within the next year")
    if not starts_at < ends_at <= starts_at + EVENT_MAX_LENGTH:
        raise HTTPException(
            status_code=400, detail="It has to end after it starts, within two weeks"
        )


def _place(location: str | None) -> str | None:
    return _words(location, MAX_EVENT_PLACE, "place") if location and location.strip() else None


def create_event(
    me: User, chat: GroupChat, member: GroupMember, title: str, starts_at: int, ends_at: int,
    time_zone: str, location: str | None, channel_id: int | None, db: Session,
) -> GroupMessage:  # fmt: skip
    title = _words(title, MAX_EVENT_TITLE, "title")
    _times(starts_at, ends_at)
    zone, place = _zone(time_zone), _place(location)
    message = _post(me, chat, member, KIND_EVENT, title, channel_id, db)
    db.add(
        GroupEvent(
            message_id=message.id, chat_id=chat.id, title=title, starts_at=starts_at,
            ends_at=ends_at, time_zone=zone, location=place,
        )
    )  # fmt: skip
    tell_chat(chat.id, db)
    db.commit()
    return message


def _event(chat: GroupChat, member: GroupMember, message_id: int, db: Session) -> tuple[GroupMessage, GroupEvent]:  # fmt: skip
    message = seen_message(chat, member, message_id, db)
    event = db.get(GroupEvent, message.id)
    if event is None or message.chat_id != chat.id:
        raise HTTPException(status_code=404, detail=MESSAGE_NOT_FOUND)
    return message, event


def change_event(
    me: User, chat: GroupChat, member: GroupMember, message_id: int, starts_at: int, ends_at: int,
    location: str | None, db: Session,
) -> None:  # fmt: skip
    """Only the host. A new time or place asks everyone who answered to check again, privately."""
    message, event = _event(chat, member, message_id, db)
    if message.sender_id != me.id:
        raise HTTPException(status_code=403, detail="Only the host can change an event")
    if event.cancelled_at is not None or not _live(message):
        raise HTTPException(status_code=403, detail="This event is off")
    _times(starts_at, ends_at)
    place = _place(location)
    changed = []
    if (starts_at, ends_at) != (event.starts_at, event.ends_at):
        changed.append("time")
    if place != event.location:
        changed.append("place")
    if not changed:
        return
    event.starts_at, event.ends_at, event.location = starts_at, ends_at, place
    event.changed_at, event.change_note = now(), " and ".join(changed) + " changed"
    for answered in db.query(GroupRsvp).filter_by(event_id=event.message_id).all():
        answered.reconfirm = True
        notify(db, int(answered.user_id), me, "chat_event", group_chat_id=chat.id)
    tell_chat(chat.id, db)
    db.commit()


def cancel_event(
    me: User, chat: GroupChat, member: GroupMember, message_id: int, db: Session
) -> None:
    message, event = _event(chat, member, message_id, db)
    if message.sender_id != me.id:
        raise HTTPException(status_code=403, detail="Only the host can call an event off")
    if event.cancelled_at is None:
        event.cancelled_at = now()
        for answered in db.query(GroupRsvp).filter_by(event_id=event.message_id).all():
            if answered.answer != "cant":
                notify(db, int(answered.user_id), me, "chat_event", group_chat_id=chat.id)
        tell_chat(chat.id, db)
        db.commit()


def rsvp(me: User, chat: GroupChat, member: GroupMember, message_id: int, answer: str | None, db: Session) -> None:  # fmt: skip
    """Answer, change, or clear (None). Nobody is told; nobody sees names."""
    message, event = _event(chat, member, message_id, db)
    if event.cancelled_at is not None or not _live(message) or event.ends_at <= now():
        raise HTTPException(status_code=403, detail="This event is over or off")
    if answer is not None and answer not in RSVP_ANSWERS:
        raise HTTPException(status_code=400, detail="Going, maybe or can't")
    mine = db.query(GroupRsvp).filter_by(event_id=event.message_id, user_id=me.id).first()
    if answer is None:
        if mine is not None:
            db.delete(mine)
    elif mine is None:
        db.add(GroupRsvp(event_id=event.message_id, user_id=me.id, answer=answer, reconfirm=False))
    else:
        mine.answer, mine.reconfirm = answer, False
    db.commit()
