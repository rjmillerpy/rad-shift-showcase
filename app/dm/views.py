"""Encrypted direct messages: /dm. The browser encrypts; the server only stores and checks."""

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.admin.models import ReportTarget
from app.admin.reports import file_report
from app.auth.models import User
from app.common.db import get_db
from app.common.deps import required_user, verified_user
from app.common.utils import get_user
from app.profile.constants import MAX_USERNAME_PATH_LEN

from . import devices as device_service
from . import service
from .constants import (
    BAD_KEY,
    COMMITMENT_BYTES,
    DEVICE_ID_PATTERN,
    IV_BYTES,
    MAX_BACKUP_BYTES,
    MAX_CIPHERTEXT_BYTES,
    MAX_DEVICES,
    MIN_BACKUP_ITERATIONS,
    NO_DEVICE,
    NOT_FOUND,
    P256_PUBLIC_KEY_BYTES,
    WRAPPED_KEY_BYTES,
)
from .franking import b64decode, valid_public_key, verify_report
from .models import DmDevice, DmMessage
from .schema import (
    BackupResponse,
    ConversationOut,
    ConversationsResponse,
    DeviceOut,
    DevicesResponse,
    MessagesResponse,
    SentResponse,
    StatusResponse,
)

dm_router = APIRouter()
B64 = Field(..., max_length=12_000)


class DeviceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device_key: str = Field(..., pattern=DEVICE_ID_PATTERN)
    public_key: str = Field(..., max_length=200)


class BackupIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    blob: str = Field(..., max_length=6_000)
    salt: str = Field(..., max_length=64)
    iv: str = Field(..., max_length=32)
    iterations: int = Field(..., ge=MIN_BACKUP_ITERATIONS, le=10_000_000)


class WrappedKey(BaseModel):
    model_config = ConfigDict(extra="forbid")
    epk: str = Field(..., max_length=100)
    iv: str = Field(..., max_length=32)
    wk: str = Field(..., max_length=100)


class MessageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device_id: int
    ciphertext: str = B64
    iv: str = Field(..., max_length=32)
    commitment: str = Field(..., max_length=64)
    keys: dict[str, WrappedKey] = Field(..., max_length=MAX_DEVICES * 2)


class OpenIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(..., max_length=MAX_USERNAME_PATH_LEN)


class ReportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(..., max_length=64)
    reason: str = Field(..., min_length=1, max_length=500)


def _bad(what: str) -> HTTPException:
    return HTTPException(status_code=422, detail=f"Malformed {what}")


def _need(value: str, what: str, size: int | None = None, max_size: int | None = None) -> bytes:
    raw = b64decode(value, size=size, max_size=max_size)
    if raw is None:
        raise _bad(what)
    return raw


def _my_device(me: User, device_id: int, db: Session) -> DmDevice:
    device = db.query(DmDevice).filter_by(id=device_id, user_id=me.id, revoked_at=None).first()
    if device is None:
        raise HTTPException(status_code=400, detail=NO_DEVICE)
    return device


# ── Devices and backup ───────────────────────────────────────────────


@dm_router.put("/devices")
def register_device(
    body: DeviceIn, me: User = Depends(verified_user), db: Session = Depends(get_db)
) -> DeviceOut:
    key = _need(body.public_key, "public key", size=P256_PUBLIC_KEY_BYTES)
    if not valid_public_key(key):
        raise _bad("public key")
    return DeviceOut.model_validate(
        device_service.device_out(device_service.register(me, body.device_key, key, db))
    )


@dm_router.get("/devices")
def my_devices(me: User = Depends(required_user), db: Session = Depends(get_db)) -> DevicesResponse:
    devices = device_service.active_devices([int(me.id)], db)
    return DevicesResponse.model_validate(
        {"devices": [device_service.device_out(d) for d in devices]}
    )


@dm_router.delete("/devices/{device_id}")
def remove_device(
    device_id: int, me: User = Depends(required_user), db: Session = Depends(get_db)
) -> StatusResponse:
    if not device_service.revoke(me, device_id, db):
        raise HTTPException(status_code=404, detail="Device not found")
    return StatusResponse(status="removed")


@dm_router.get("/backup")
def get_backup(me: User = Depends(required_user), db: Session = Depends(get_db)) -> BackupResponse:
    return BackupResponse.model_validate({"backup": device_service.backup_out(me, db)})


@dm_router.put("/backup")
def put_backup(
    body: BackupIn, me: User = Depends(verified_user), db: Session = Depends(get_db)
) -> StatusResponse:
    blob = _need(body.blob, "backup", max_size=MAX_BACKUP_BYTES)
    salt = _need(body.salt, "salt", size=16)
    iv = _need(body.iv, "iv", size=IV_BYTES)
    device_service.save_backup(me, blob, salt, iv, body.iterations, db)
    return StatusResponse(status="saved")


@dm_router.delete("/backup")
def remove_backup(
    me: User = Depends(required_user), db: Session = Depends(get_db)
) -> StatusResponse:
    device_service.delete_backup(me, db)
    return StatusResponse(status="removed")


# ── Conversations ────────────────────────────────────────────────────


@dm_router.get("/conversations")
def conversations(
    me: User = Depends(required_user), db: Session = Depends(get_db)
) -> ConversationsResponse:
    return ConversationsResponse.model_validate(
        {"conversations": service.list_conversations(me, db)}
    )


@dm_router.post("/conversations")
def open_conversation(
    body: OpenIn, me: User = Depends(verified_user), db: Session = Depends(get_db)
) -> ConversationOut:
    other = get_user(body.username, db)
    if other is None:
        raise HTTPException(status_code=404, detail="User not found")
    conv = service.open_conversation(me, other, db)
    return ConversationOut.model_validate(service.conversation_out(conv, me, db))


@dm_router.get("/conversations/{conv_id}")
def conversation(
    conv_id: int, me: User = Depends(required_user), db: Session = Depends(get_db)
) -> ConversationOut:
    return ConversationOut.model_validate(
        service.conversation_out(service.my_conversation(me, conv_id, db), me, db)
    )


@dm_router.get("/conversations/{conv_id}/messages")
def messages(
    conv_id: int,
    device_id: int = Query(...),
    before: int | None = Query(None, ge=1),
    me: User = Depends(required_user),
    db: Session = Depends(get_db),
) -> MessagesResponse:
    conv = service.my_conversation(me, conv_id, db)
    page = service.page(me, conv, _my_device(me, device_id, db), before, db)
    return MessagesResponse.model_validate({"messages": page})


@dm_router.post("/conversations/{conv_id}/messages")
def send_message(
    body: MessageIn,
    conv_id: int = Path(...),
    me: User = Depends(verified_user),
    db: Session = Depends(get_db),
) -> SentResponse:
    conv = service.my_conversation(me, conv_id, db)
    keys = {}
    for device_id, wrapped in body.keys.items():
        if not device_id.isdigit():
            raise _bad("device id")
        epk = _need(wrapped.epk, "ephemeral key", size=P256_PUBLIC_KEY_BYTES)
        if not valid_public_key(epk):
            raise _bad("ephemeral key")
        _need(wrapped.iv, "key iv", size=IV_BYTES)
        _need(wrapped.wk, "wrapped key", size=WRAPPED_KEY_BYTES)
        keys[device_id] = wrapped.model_dump()
    message = service.send(
        me,
        conv,
        {
            "device_id": body.device_id,
            "ciphertext": _need(body.ciphertext, "ciphertext", max_size=MAX_CIPHERTEXT_BYTES),
            "iv": _need(body.iv, "iv", size=IV_BYTES),
            "commitment": _need(body.commitment, "commitment", size=COMMITMENT_BYTES),
            "keys": keys,
        },
        db,
    )
    return SentResponse(id=message.id, created_at=message.created_at)


@dm_router.post("/conversations/{conv_id}/accept")
def accept(
    conv_id: int, me: User = Depends(required_user), db: Session = Depends(get_db)
) -> StatusResponse:
    service.accept(me, service.my_conversation(me, conv_id, db), db)
    return StatusResponse(status="active")


@dm_router.delete("/conversations/{conv_id}")
def hide(
    conv_id: int, me: User = Depends(required_user), db: Session = Depends(get_db)
) -> StatusResponse:
    service.hide(me, service.my_conversation(me, conv_id, db), db)
    return StatusResponse(status="hidden")


@dm_router.post("/messages/{message_id}/report")
def report(
    message_id: int,
    body: ReportIn,
    me: User = Depends(verified_user),
    db: Session = Depends(get_db),
) -> StatusResponse:
    message = db.get(DmMessage, message_id)
    if message is None or message.sender_id == me.id:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    service.my_conversation(me, int(message.conversation_id), db)
    key = _need(body.key, "key", size=32)
    text = verify_report(
        key,
        bytes(message.commitment),
        bytes(message.iv),
        bytes(message.ciphertext),
        int(message.conversation_id),
        int(message.sender_id),
    )
    if text is None:
        raise HTTPException(status_code=400, detail=BAD_KEY)
    status = file_report(
        ReportTarget.MESSAGE,
        int(message.id),
        me,
        body.reason,
        db,
        owner_id=int(message.sender_id),
        evidence=text,
    )
    return StatusResponse(status=status)
