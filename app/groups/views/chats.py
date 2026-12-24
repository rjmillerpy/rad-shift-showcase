"""Listing, starting, changing, leaving, ending, reviving and forking chats."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth.models import User
from app.common.db import get_db
from app.common.deps import required_user, verified_user
from app.common.schema import StatusResponse

from .. import chats
from ..access import my_chat, tell_chat
from ..invites import my_invitations
from ..listing import chat_out, my_chats
from ..rules import change_rules
from ..schema import (
    ChatIn,
    ChatOut,
    ChatsResponse,
    EndedChatsResponse,
    ForkIn,
    MySettingsIn,
    NameIn,
    RulesIn,
)
from ._deps import Seat, seat, verified_seat

router = APIRouter()


def _out(me: User, chat_id: int, db: Session) -> ChatOut:
    chat, member = my_chat(me, chat_id, db)
    return ChatOut.model_validate(chat_out(me, chat, member, db))


@router.get("")
def list_chats(me: User = Depends(required_user), db: Session = Depends(get_db)) -> ChatsResponse:
    return ChatsResponse.model_validate(
        {"chats": my_chats(me, db), "invitations": my_invitations(me, db)}
    )


@router.post("")
def start_chat(
    body: ChatIn, me: User = Depends(verified_user), db: Session = Depends(get_db)
) -> ChatOut:
    made = chats.create_chat(me, body.name, body.rules, body.usernames, db, announce=body.announce)
    return _out(me, made.id, db)


@router.get("/ended")
def ended(me: User = Depends(required_user), db: Session = Depends(get_db)) -> EndedChatsResponse:
    """Chats I was in that ended in the last 30 days and can be revived."""
    return EndedChatsResponse.model_validate({"chats": chats.ended_chats(me, db)})


@router.post("/{chat_id}/revive")
def revive(
    chat_id: int, me: User = Depends(verified_user), db: Session = Depends(get_db)
) -> ChatOut:
    return _out(me, chats.revive(me, chat_id, db).id, db)


@router.get("/{chat_id}")
def get_chat(at: Seat = Depends(seat)) -> ChatOut:
    return ChatOut.model_validate(chat_out(at.me, at.chat, at.member, at.db))


@router.put("/{chat_id}/name")
def rename(body: NameIn, at: Seat = Depends(verified_seat)) -> ChatOut:
    chats.rename(at.me, at.chat, at.member, body.name, at.db)
    return _out(at.me, at.chat.id, at.db)


@router.put("/{chat_id}/rules")
def put_rules(body: RulesIn, at: Seat = Depends(verified_seat)) -> ChatOut:
    change_rules(at.me, at.chat, at.member, body.rules, at.db)
    return _out(at.me, at.chat.id, at.db)


@router.put("/{chat_id}/me")
def my_settings(body: MySettingsIn, at: Seat = Depends(seat)) -> ChatOut:
    at.member.show_receipts, at.member.notify = body.show_receipts, body.notify
    tell_chat(at.chat.id, at.db)
    at.db.commit()
    return _out(at.me, at.chat.id, at.db)


@router.post("/{chat_id}/leave")
def leave(at: Seat = Depends(seat)) -> StatusResponse:
    chats.leave(at.me, at.chat, at.member, at.db)
    return StatusResponse(status="left")


@router.post("/{chat_id}/end")
def end(at: Seat = Depends(seat)) -> StatusResponse:
    chats.end_chat(at.me, at.chat, at.member, at.db)
    return StatusResponse(status="ended")


@router.post("/{chat_id}/fork")
def fork(body: ForkIn, at: Seat = Depends(verified_seat)) -> ChatOut:
    new = chats.fork(at.me, at.chat, at.member, body.name, body.include_admins, at.db)
    return _out(at.me, new.id, at.db)
