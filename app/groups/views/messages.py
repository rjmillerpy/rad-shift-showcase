"""Reading, sending, reacting to, deleting and reporting messages."""

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile

from app.common.schema import StatusResponse

from .. import messages, reports
from ..constants import MAX_TEXT
from ..schema import MessagesResponse, ReactionIn, ReasonIn, SentResponse
from ._deps import Seat, seat, verified_seat

router = APIRouter()


@router.get("/{chat_id}/messages")
def list_messages(
    before: int | None = Query(None, ge=1),
    channel: int | None = Query(None, ge=0),
    thread: int | None = Query(None, ge=1),
    at: Seat = Depends(seat),
) -> MessagesResponse:
    page, has_more = messages.page(at.me, at.chat, at.member, before, at.db, channel, thread)
    return MessagesResponse.model_validate({"messages": page, "has_more": has_more})


@router.post("/{chat_id}/messages")
def send_message(
    text: str | None = Form(None, max_length=MAX_TEXT),
    post_id: int | None = Form(None),
    reply_to: int | None = Form(None),
    channel_id: int | None = Form(None, ge=0),
    thread_of: int | None = Form(None, ge=1),
    image: UploadFile | None = File(None),
    at: Seat = Depends(verified_seat),
) -> SentResponse:
    picture = image if image is not None and image.filename else None
    sent = messages.send(
        at.me, at.chat, at.member, text, picture, post_id, reply_to, at.db, channel_id, thread_of
    )
    return SentResponse(id=sent.id)


@router.delete("/{chat_id}/messages/{message_id}")
def delete_message(message_id: int, at: Seat = Depends(seat)) -> StatusResponse:
    messages.delete_own(at.me, at.chat, at.member, message_id, at.db)
    return StatusResponse(status="deleted")


@router.put("/{chat_id}/messages/{message_id}/reaction")
def react(message_id: int, body: ReactionIn, at: Seat = Depends(verified_seat)) -> StatusResponse:
    messages.react(at.me, at.chat, at.member, message_id, body.emoji, body.on, at.db)
    return StatusResponse(status="on" if body.on else "off")


@router.post("/{chat_id}/messages/{message_id}/report")
def report_message(
    message_id: int, body: ReasonIn, at: Seat = Depends(verified_seat)
) -> StatusResponse:
    return StatusResponse(
        status=reports.report_message(at.me, at.chat, at.member, message_id, body.reason, at.db)
    )


@router.post("/{chat_id}/members/{username}/report")
def report_member(
    username: str, body: ReasonIn, at: Seat = Depends(verified_seat)
) -> StatusResponse:
    return StatusResponse(
        status=reports.report_member(at.me, at.chat, at.member, username, body.reason, at.db)
    )


@router.post("/{chat_id}/report")
def report_chat(body: ReasonIn, at: Seat = Depends(verified_seat)) -> StatusResponse:
    return StatusResponse(status=reports.report_chat(at.me, at.chat, at.member, body.reason, at.db))
