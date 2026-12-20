"""Conversations: who may message whom, requests, sending and reading.

Someone you don't follow lands in your requests: they can send a few
messages until you accept, and you're told once. Under-18s get messages
only from people they follow. Blocks stop everything both ways.
"""

import time
from typing import Any

from fastapi import HTTPException
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.auth.age import ADULT_AGE, age_on, today
from app.auth.models import User
from app.blocks.service import is_blocked
from app.follow.service import is_following
from app.notifications.service import notify
from app.realtime.bus import publish

from .constants import (
    CANT_MESSAGE,
    DEVICES_CHANGED,
    MAX_REQUEST_MESSAGES,
    MESSAGES_PAGE,
    MINOR_NEEDS_FOLLOW,
    NO_DEVICE,
    NOT_FOUND,
    REQUEST_LIMIT,
    STATUS_ACTIVE,
    STATUS_REQUEST,
)
from .devices import active_devices, device_out
from .franking import b64
from .models import DmConversation, DmDevice, DmMessage


def _is_minor(user: User) -> bool:
    born = user.birthdate
    return born is not None and age_on(born, today()) < ADULT_AGE  # type: ignore[arg-type]


def other_id(conv: DmConversation, me_id: int) -> int:
    return int(conv.user_b_id if conv.user_a_id == me_id else conv.user_a_id)


def _side(conv: DmConversation, me_id: int) -> str:
    return "a" if conv.user_a_id == me_id else "b"


def may_message(sender: User, recipient: User, db: Session) -> None:
    if (
        recipient.is_hidden
        or recipient.id == sender.id
        or is_blocked(int(sender.id), int(recipient.id), db)
    ):
        raise HTTPException(status_code=403, detail=CANT_MESSAGE)
    if _is_minor(recipient) and not is_following(int(recipient.id), int(sender.id), db):
        raise HTTPException(status_code=403, detail=MINOR_NEEDS_FOLLOW)


def open_conversation(me: User, other: User, db: Session) -> DmConversation:
    may_message(me, other, db)
    low, high = sorted((int(me.id), int(other.id)))
    conv = db.query(DmConversation).filter_by(user_a_id=low, user_b_id=high).first()
    if conv is None:
        follows_me = is_following(int(other.id), int(me.id), db)
        conv = DmConversation(
            user_a_id=low,
            user_b_id=high,
            status=STATUS_ACTIVE if follows_me else STATUS_REQUEST,
            requested_by=None if follows_me else me.id,
            created_at=int(time.time()),
        )
        db.add(conv)
        db.commit()
    return conv


def my_conversation(me: User, conv_id: int, db: Session) -> DmConversation:
    conv = db.get(DmConversation, conv_id)
    if conv is None or me.id not in (conv.user_a_id, conv.user_b_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return conv


def conversation_out(conv: DmConversation, me: User, db: Session) -> dict[str, Any]:
    other = db.get(User, other_id(conv, int(me.id)))
    read_id = conv.a_read_id if _side(conv, int(me.id)) == "a" else conv.b_read_id
    unread = (
        db.query(DmMessage.id)
        .filter(
            DmMessage.conversation_id == conv.id,
            DmMessage.sender_id != me.id,
            DmMessage.id > (read_id or 0),
        )
        .count()
    )
    return {
        "id": conv.id,
        "me_id": me.id,
        "username": other.username if other else "",
        "profile_picture_url": other.profile_picture_url if other else None,
        "status": conv.status,
        "requested_by_me": conv.requested_by == me.id,
        "last_message_at": conv.last_message_at,
        "unread": unread,
        "devices": [
            {**device_out(d), "mine": d.user_id == me.id}
            for d in active_devices([int(conv.user_a_id), int(conv.user_b_id)], db)
        ],
    }


def list_conversations(me: User, db: Session) -> list[dict[str, Any]]:
    convs = (
        db.query(DmConversation)
        .filter(
            or_(
                and_(DmConversation.user_a_id == me.id, DmConversation.a_hidden.is_(None)),
                and_(DmConversation.user_b_id == me.id, DmConversation.b_hidden.is_(None)),
            ),
            or_(DmConversation.last_message_at.isnot(None), DmConversation.requested_by.is_(None)),
        )
        .order_by(DmConversation.last_message_at.desc().nullslast(), DmConversation.id.desc())
        .limit(200)
        .all()
    )
    out = []
    for conv in convs:
        other = db.get(User, other_id(conv, int(me.id)))
        if other is None or other.is_hidden or is_blocked(int(me.id), int(other.id), db):
            continue
        out.append(conversation_out(conv, me, db))
    return out


def send(me: User, conv: DmConversation, body: dict[str, Any], db: Session) -> DmMessage:
    other = db.get(User, other_id(conv, int(me.id)))
    if other is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    may_message(me, other, db)
    if conv.status == STATUS_REQUEST:
        if conv.requested_by != me.id:
            conv.status, conv.requested_by = STATUS_ACTIVE, None  # replying accepts
        else:
            sent = (
                db.query(DmMessage.id).filter_by(conversation_id=conv.id, sender_id=me.id).count()
            )
            if sent >= MAX_REQUEST_MESSAGES:
                raise HTTPException(status_code=429, detail=REQUEST_LIMIT)
    devices = active_devices([int(conv.user_a_id), int(conv.user_b_id)], db)
    mine = [d for d in devices if d.user_id == me.id and d.id == body["device_id"]]
    if not mine:
        raise HTTPException(status_code=400, detail=NO_DEVICE)
    if {str(d.id) for d in devices} != set(body["keys"]) or not any(
        d.user_id == other.id for d in devices
    ):
        raise HTTPException(status_code=409, detail=DEVICES_CHANGED)
    now = int(time.time())
    first_request = conv.status == STATUS_REQUEST and conv.last_message_at is None
    message = DmMessage(
        conversation_id=conv.id,
        sender_id=me.id,
        sender_device_id=mine[0].id,
        ciphertext=body["ciphertext"],
        iv=body["iv"],
        commitment=body["commitment"],
        keys=body["keys"],
        created_at=now,
    )
    db.add(message)
    db.flush()
    conv.last_message_at = now
    conv.a_hidden = conv.b_hidden = None
    if _side(conv, int(me.id)) == "a":
        conv.a_read_id = message.id
    else:
        conv.b_read_id = message.id
    if first_request:
        notify(db, int(other.id), me, "message_request")
    publish(db, [int(me.id), int(other.id)], {"type": "dm", "conversation_id": conv.id})
    db.commit()
    return message


def message_out(message: DmMessage, device_id: int) -> dict[str, Any]:
    return {
        "id": message.id,
        "sender_id": message.sender_id,
        "sender_device_id": message.sender_device_id,
        "ciphertext": b64(bytes(message.ciphertext)),
        "iv": b64(bytes(message.iv)),
        "commitment": b64(bytes(message.commitment)),
        "key": (message.keys or {}).get(str(device_id)),
        "created_at": message.created_at,
    }


def page(
    me: User, conv: DmConversation, device: DmDevice, before: int | None, db: Session
) -> list[dict]:
    query = db.query(DmMessage).filter(DmMessage.conversation_id == conv.id)
    if before is not None:
        query = query.filter(DmMessage.id < before)
    rows = query.order_by(DmMessage.id.desc()).limit(MESSAGES_PAGE).all()
    if rows and before is None:
        newest = int(rows[0].id)
        if _side(conv, int(me.id)) == "a":
            conv.a_read_id = max(conv.a_read_id or 0, newest)
        else:
            conv.b_read_id = max(conv.b_read_id or 0, newest)
        db.commit()
    return [message_out(m, int(device.id)) for m in reversed(rows)]


def accept(me: User, conv: DmConversation, db: Session) -> None:
    if conv.status == STATUS_REQUEST and conv.requested_by != me.id:
        conv.status, conv.requested_by = STATUS_ACTIVE, None
        db.commit()


def hide(me: User, conv: DmConversation, db: Session) -> None:
    """Delete for me: gone from my list until a new message arrives. Declining a request does this."""
    now = int(time.time())
    if _side(conv, int(me.id)) == "a":
        conv.a_hidden = now
    else:
        conv.b_hidden = now
    db.commit()
