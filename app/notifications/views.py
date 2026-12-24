"""The bell: /notifications."""

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.auth.models import User
from app.common.db import get_db
from app.common.deps import required_user
from app.common.schema import FrozenModel

from .service import KINDS, grouped, kinds_off, mark_all_read, set_kinds_off, unread_count

notifications_router = APIRouter()
Kind = Literal[
    "like",
    "repost",
    "reply",
    "follow",
    "message_request",
    "chat_invite",
    "chat_mention",
    "chat_event",
]


class NotificationGroup(FrozenModel):
    kind: str
    post_id: int | None
    group_chat_id: int | None = None
    group_chat_name: str | None = None
    actors: list[str]
    actor_count: int
    latest_at: int
    unread: bool


class NotificationsResponse(FrozenModel):
    groups: list[NotificationGroup]
    unread: int


class UnreadResponse(FrozenModel):
    unread: int


class NotificationSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    off: list[Kind] = Field(default_factory=list, max_length=len(KINDS))


@notifications_router.get("")
def list_notifications(
    user: User = Depends(required_user), db: Session = Depends(get_db)
) -> NotificationsResponse:
    return NotificationsResponse.model_validate(
        {"groups": grouped(user, db), "unread": unread_count(user, db)}
    )


@notifications_router.get("/unread")
def unread(user: User = Depends(required_user), db: Session = Depends(get_db)) -> UnreadResponse:
    return UnreadResponse(unread=unread_count(user, db))


@notifications_router.post("/read")
def read_all(user: User = Depends(required_user), db: Session = Depends(get_db)) -> UnreadResponse:
    mark_all_read(user, db)
    return UnreadResponse(unread=0)


@notifications_router.get("/settings")
def get_settings(user: User = Depends(required_user)) -> NotificationSettings:
    return NotificationSettings(off=sorted(kinds_off(user)))


@notifications_router.put("/settings")
def put_settings(
    body: NotificationSettings, user: User = Depends(required_user), db: Session = Depends(get_db)
) -> NotificationSettings:
    return NotificationSettings(off=set_kinds_off(user, body.off, db))
