"""Invitations and invite links."""

from fastapi import APIRouter, Depends, Path
from sqlalchemy.orm import Session

from app.auth.models import User
from app.common.db import get_db
from app.common.deps import required_user, verified_user
from app.common.schema import StatusResponse

from .. import invites
from ..access import need_admin
from ..schema import (
    InvitedResponse,
    JoinIn,
    LinkIn,
    LinksResponse,
    PeopleIn,
    Preview,
    SentResponse,
)
from ._deps import Seat, verified_seat

router = APIRouter()
Token = Path(..., min_length=16, max_length=64)


@router.get("/join/{token}")
def preview(
    token: str = Token, me: User = Depends(required_user), db: Session = Depends(get_db)
) -> Preview:
    """The chat's name, size and rules, before deciding."""
    return Preview.model_validate(invites.link_preview(me, token, db))


@router.post("/join/{token}")
def join(
    body: JoinIn,
    token: str = Token,
    me: User = Depends(verified_user),
    db: Session = Depends(get_db),
) -> SentResponse:
    return SentResponse(id=invites.join_by_link(me, token, body.rules_version, db).id)


@router.post("/invitations/{invitation_id}/accept")
def accept(
    invitation_id: int,
    body: JoinIn,
    me: User = Depends(verified_user),
    db: Session = Depends(get_db),
) -> SentResponse:
    chat = invites.accept(me, invitation_id, body.rules_version, body.share_history, db)
    return SentResponse(id=chat.id)


@router.post("/invitations/{invitation_id}/decline")
def decline(
    invitation_id: int, me: User = Depends(required_user), db: Session = Depends(get_db)
) -> StatusResponse:
    invites.decline(me, invitation_id, db)
    return StatusResponse(status="declined")


@router.post("/{chat_id}/invitations")
def invite(body: PeopleIn, at: Seat = Depends(verified_seat)) -> InvitedResponse:
    """Any member can invite; the people invited choose whether to join."""
    invited = invites.invite_people(at.me, at.chat, body.usernames, at.db)
    at.db.commit()
    return InvitedResponse(invited=invited)


@router.get("/{chat_id}/links")
def list_links(at: Seat = Depends(verified_seat)) -> LinksResponse:
    need_admin(at.member)
    return LinksResponse.model_validate({"links": invites.links(at.chat, at.db)})


@router.post("/{chat_id}/links")
def make_link(body: LinkIn, at: Seat = Depends(verified_seat)) -> LinksResponse:
    need_admin(at.member)
    invites.make_link(at.me, at.chat, body.max_uses, at.db)
    return LinksResponse.model_validate({"links": invites.links(at.chat, at.db)})


@router.delete("/{chat_id}/links/{link_id}")
def revoke_link(link_id: int, at: Seat = Depends(verified_seat)) -> LinksResponse:
    need_admin(at.member)
    invites.revoke_link(at.chat, link_id, at.db)
    return LinksResponse.model_validate({"links": invites.links(at.chat, at.db)})
