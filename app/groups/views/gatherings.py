"""Polls and events in chats (tool "polls_events")."""

from fastapi import APIRouter, Depends

from app.common.schema import StatusResponse

from .. import gatherings
from ..schema import BallotChoiceIn, CreatedResponse, EventChangeIn, EventIn, PollIn, RsvpIn
from ._deps import Seat, verified_seat

router = APIRouter()


@router.post("/{chat_id}/polls")
def create_poll(body: PollIn, at: Seat = Depends(verified_seat)) -> CreatedResponse:
    made = gatherings.create_poll(
        at.me,
        at.chat,
        at.member,
        body.question,
        body.options,
        body.closes_at,
        body.channel_id,
        at.db,
    )
    return CreatedResponse(id=made.id)


@router.put("/{chat_id}/polls/{message_id}/ballot")
def vote(
    message_id: int, body: BallotChoiceIn, at: Seat = Depends(verified_seat)
) -> StatusResponse:
    gatherings.vote(at.me, at.chat, at.member, message_id, body.choice, at.db)
    return StatusResponse(status="saved" if body.choice is not None else "cleared")


@router.post("/{chat_id}/polls/{message_id}/cancel")
def cancel_poll(message_id: int, at: Seat = Depends(verified_seat)) -> StatusResponse:
    gatherings.cancel_poll(at.me, at.chat, at.member, message_id, at.db)
    return StatusResponse(status="cancelled")


@router.post("/{chat_id}/events")
def create_event(body: EventIn, at: Seat = Depends(verified_seat)) -> CreatedResponse:
    made = gatherings.create_event(
        at.me, at.chat, at.member, body.title, body.starts_at, body.ends_at,
        body.time_zone, body.location, body.channel_id, at.db,
    )  # fmt: skip
    return CreatedResponse(id=made.id)


@router.put("/{chat_id}/events/{message_id}")
def change_event(
    message_id: int, body: EventChangeIn, at: Seat = Depends(verified_seat)
) -> StatusResponse:
    gatherings.change_event(
        at.me, at.chat, at.member, message_id, body.starts_at, body.ends_at, body.location, at.db
    )
    return StatusResponse(status="changed")


@router.post("/{chat_id}/events/{message_id}/cancel")
def cancel_event(message_id: int, at: Seat = Depends(verified_seat)) -> StatusResponse:
    gatherings.cancel_event(at.me, at.chat, at.member, message_id, at.db)
    return StatusResponse(status="cancelled")


@router.put("/{chat_id}/events/{message_id}/rsvp")
def rsvp(message_id: int, body: RsvpIn, at: Seat = Depends(verified_seat)) -> StatusResponse:
    gatherings.rsvp(at.me, at.chat, at.member, message_id, body.answer, at.db)
    return StatusResponse(status=body.answer or "cleared")
