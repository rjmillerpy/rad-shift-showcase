"""Optional chat tools: switches, channels, slow mode, pins and closing threads."""

from fastapi import APIRouter, Depends, Query

from app.common.schema import StatusResponse

from .. import announce, messages, tools
from ..schema import (
    ArchiveIn,
    AudienceOut,
    ChannelIn,
    CloseThreadIn,
    CreatedResponse,
    MembersPage,
    MessagesResponse,
    PinIn,
    PosterIn,
    SlowIn,
    ToolsIn,
    ToolsResponse,
)
from ._deps import Seat, seat, verified_seat

router = APIRouter()


@router.get("/{chat_id}/tools")
def overview(at: Seat = Depends(seat)) -> ToolsResponse:
    return ToolsResponse.model_validate(tools.overview(at.me, at.chat, at.member, at.db))


@router.put("/{chat_id}/tools")
def set_tools(body: ToolsIn, at: Seat = Depends(verified_seat)) -> StatusResponse:
    tools.set_tools(at.me, at.chat, at.member, body.model_dump(), at.db)
    return StatusResponse(status="saved")


@router.post("/{chat_id}/channels")
def add_channel(body: ChannelIn, at: Seat = Depends(verified_seat)) -> CreatedResponse:
    channel = tools.add_channel(at.me, at.chat, at.member, body.name, at.db)
    return CreatedResponse(id=channel.id)


@router.put("/{chat_id}/channels/{channel_id}")
def rename_channel(
    channel_id: int, body: ChannelIn, at: Seat = Depends(verified_seat)
) -> StatusResponse:
    tools.rename_channel(at.me, at.chat, at.member, channel_id, body.name, at.db)
    return StatusResponse(status="renamed")


@router.put("/{chat_id}/channels/{channel_id}/archive")
def archive_channel(
    channel_id: int, body: ArchiveIn, at: Seat = Depends(verified_seat)
) -> StatusResponse:
    tools.archive_channel(at.me, at.chat, at.member, channel_id, body.archived, at.db)
    return StatusResponse(status="archived" if body.archived else "restored")


@router.put("/{chat_id}/channels/{channel_key}/slow")
def slow_mode(channel_key: int, body: SlowIn, at: Seat = Depends(verified_seat)) -> StatusResponse:
    """channel_key 0 is main chat."""
    tools.set_slow(
        at.me, at.chat, at.member, channel_key, body.seconds, body.hours, body.rule, at.db
    )
    return StatusResponse(status="off" if body.seconds == 0 else "on")


@router.put("/{chat_id}/messages/{message_id}/pin")
def pin(message_id: int, body: PinIn, at: Seat = Depends(verified_seat)) -> StatusResponse:
    tools.pin(at.me, at.chat, at.member, message_id, body.on, at.db)
    return StatusResponse(status="pinned" if body.on else "unpinned")


@router.get("/{chat_id}/pins")
def pinned(channel: int | None = Query(None, ge=0), at: Seat = Depends(seat)) -> MessagesResponse:
    rows = tools.pinned(at.chat, at.member, channel or None, at.db)
    out = [m for m in messages.messages_out(at.me, at.chat, rows, at.db) if m["state"] == "ok"]
    return MessagesResponse.model_validate({"messages": out, "has_more": False})


@router.put("/{chat_id}/messages/{message_id}/thread")
def close_thread(
    message_id: int, body: CloseThreadIn, at: Seat = Depends(verified_seat)
) -> StatusResponse:
    tools.close_thread(at.me, at.chat, at.member, message_id, body.rule, at.db)
    return StatusResponse(status="closed" if body.rule else "open")


# ── Announcement chats ───────────────────────────────────────────────


@router.put("/{chat_id}/posters/{username}")
def set_poster(username: str, body: PosterIn, at: Seat = Depends(verified_seat)) -> StatusResponse:
    announce.set_poster(at.me, at.chat, at.member, username, body.on, body.rule, at.db)
    return StatusResponse(status="ok")


@router.put("/{chat_id}/messages/{message_id}/thread/open")
def open_thread(message_id: int, at: Seat = Depends(verified_seat)) -> StatusResponse:
    announce.open_thread(at.me, at.chat, at.member, message_id, at.db)
    return StatusResponse(status="ok")


@router.get("/{chat_id}/audience")
def audience(at: Seat = Depends(seat)) -> AudienceOut:
    return AudienceOut.model_validate(announce.audience(at.me, at.chat, at.db))


@router.get("/{chat_id}/members")
def members(
    q: str | None = Query(None, max_length=40),
    after: int | None = Query(None, ge=1),
    at: Seat = Depends(seat),
) -> MembersPage:
    return MembersPage.model_validate(announce.search_members(at.chat, q, after, at.db))
