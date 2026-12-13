"""Response shapes for /dm (requests are validated in views.py)."""

from app.common.schema import FrozenModel


class DeviceOut(FrozenModel):
    id: int
    public_key: str
    created_at: int


class ConversationDevice(DeviceOut):
    mine: bool


class DevicesResponse(FrozenModel):
    devices: list[DeviceOut]


class BackupOut(FrozenModel):
    blob: str
    salt: str
    iv: str
    iterations: int
    updated_at: int


class BackupResponse(FrozenModel):
    backup: BackupOut | None


class StatusResponse(FrozenModel):
    status: str


class ConversationOut(FrozenModel):
    id: int
    me_id: int
    username: str
    profile_picture_url: str | None
    status: str
    requested_by_me: bool
    last_message_at: int | None
    unread: int
    devices: list[ConversationDevice]


class ConversationsResponse(FrozenModel):
    conversations: list[ConversationOut]


class WrappedKeyOut(FrozenModel):
    epk: str
    iv: str
    wk: str


class MessageOut(FrozenModel):
    id: int
    sender_id: int
    sender_device_id: int | None
    ciphertext: str
    iv: str
    commitment: str
    # The message key wrapped for the asking device only.
    key: WrappedKeyOut | None
    created_at: int


class MessagesResponse(FrozenModel):
    messages: list[MessageOut]


class SentResponse(FrozenModel):
    id: int
    created_at: int
