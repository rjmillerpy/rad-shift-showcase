"""What admins can do, and what members can see and vote on."""

from fastapi import APIRouter, Depends, Query

from app.common.schema import StatusResponse

from .. import moderation, votes
from ..schema import (
    BallotIn,
    BanIn,
    BansResponse,
    LogResponse,
    MuteIn,
    RoleIn,
    RuleIn,
    VoteIn,
    VotesResponse,
)
from ._deps import Seat, seat, verified_seat

router = APIRouter()


@router.post("/{chat_id}/messages/{message_id}/remove")
def remove_message(
    message_id: int, body: RuleIn, at: Seat = Depends(verified_seat)
) -> StatusResponse:
    moderation.remove_message(at.me, at.chat, at.member, message_id, body.rule, at.db)
    return StatusResponse(status="removed")


@router.post("/{chat_id}/messages/{message_id}/restore")
def restore_message(message_id: int, at: Seat = Depends(verified_seat)) -> StatusResponse:
    moderation.restore_message(at.me, at.chat, at.member, message_id, at.db)
    return StatusResponse(status="restored")


@router.post("/{chat_id}/mutes")
def mute(body: MuteIn, at: Seat = Depends(verified_seat)) -> StatusResponse:
    moderation.mute(at.me, at.chat, at.member, body.username, body.hours, body.rule, at.db)
    return StatusResponse(status="muted")


@router.delete("/{chat_id}/mutes/{username}")
def unmute(username: str, at: Seat = Depends(verified_seat)) -> StatusResponse:
    moderation.unmute(at.me, at.chat, at.member, username, at.db)
    return StatusResponse(status="unmuted")


@router.get("/{chat_id}/bans")
def list_bans(at: Seat = Depends(seat)) -> BansResponse:
    return BansResponse.model_validate({"bans": moderation.bans(at.chat, at.db)})


@router.post("/{chat_id}/bans")
def ban(body: BanIn, at: Seat = Depends(verified_seat)) -> StatusResponse:
    moderation.ban(
        at.me, at.chat, at.member, body.username, body.days, body.permanent, body.rule, at.db
    )
    return StatusResponse(status="removed" if body.days == 0 and not body.permanent else "banned")


@router.post("/{chat_id}/bans/{ban_id}/confirm")
def confirm_ban(ban_id: int, at: Seat = Depends(verified_seat)) -> StatusResponse:
    """A second admin agrees to a permanent ban."""
    moderation.confirm_permanent(at.me, at.chat, at.member, ban_id, at.db)
    return StatusResponse(status="permanent")


@router.delete("/{chat_id}/bans/{ban_id}")
def lift_ban(ban_id: int, at: Seat = Depends(verified_seat)) -> StatusResponse:
    moderation.lift_ban(at.me, at.chat, at.member, ban_id, at.db)
    return StatusResponse(status="lifted")


@router.put("/{chat_id}/members/{username}/role")
def set_role(username: str, body: RoleIn, at: Seat = Depends(verified_seat)) -> StatusResponse:
    moderation.set_role(at.me, at.chat, at.member, username, body.role, at.db)
    return StatusResponse(status=body.role)


@router.get("/{chat_id}/log")
def mod_log(before: int | None = Query(None, ge=1), at: Seat = Depends(seat)) -> LogResponse:
    """Everything the admins did, open to every member."""
    return LogResponse.model_validate({"actions": moderation.mod_log(at.chat, before, at.db)})


@router.get("/{chat_id}/votes")
def list_votes(at: Seat = Depends(seat)) -> VotesResponse:
    return VotesResponse.model_validate({"votes": votes.votes(at.me, at.chat, at.member, at.db)})


@router.post("/{chat_id}/votes")
def open_vote(body: VoteIn, at: Seat = Depends(verified_seat)) -> StatusResponse:
    votes.open_vote(at.me, at.chat, body.kind, body.username, at.db)
    return StatusResponse(status="open")


@router.post("/{chat_id}/votes/{vote_id}")
def cast(vote_id: int, body: BallotIn, at: Seat = Depends(verified_seat)) -> StatusResponse:
    votes.cast(at.me, at.chat, vote_id, body.yes, at.db)
    return StatusResponse(status="counted")
