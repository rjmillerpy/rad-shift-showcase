"""Devices, conversations and encrypted messages."""

from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, Integer, LargeBinary, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.common.db import Base


def _user() -> ForeignKey:
    return ForeignKey("users.id", ondelete="CASCADE")


class DmDevice(Base):
    __tablename__ = "dm_devices"
    __table_args__ = (UniqueConstraint("user_id", "device_key", name="uq_dm_device"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, _user(), index=True)
    # The browser's own random name for itself.
    device_key: Mapped[str] = mapped_column(String(64))
    public_key: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[int] = mapped_column(Integer)
    revoked_at: Mapped[int | None] = mapped_column(Integer)


class DmKeyBackup(Base):
    """A private key encrypted with the person's recovery passphrase (PBKDF2 + AES-GCM, in the browser)."""

    __tablename__ = "dm_key_backups"

    user_id: Mapped[int] = mapped_column(Integer, _user(), primary_key=True)
    blob: Mapped[bytes] = mapped_column(LargeBinary)
    salt: Mapped[bytes] = mapped_column(LargeBinary)
    iv: Mapped[bytes] = mapped_column(LargeBinary)
    iterations: Mapped[int] = mapped_column(Integer)
    updated_at: Mapped[int] = mapped_column(Integer)


class DmConversation(Base):
    __tablename__ = "dm_conversations"
    __table_args__ = (UniqueConstraint("user_a_id", "user_b_id", name="uq_dm_pair"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # user_a_id < user_b_id, so each pair has one conversation.
    user_a_id: Mapped[int] = mapped_column(Integer, _user(), index=True)
    user_b_id: Mapped[int] = mapped_column(Integer, _user(), index=True)
    status: Mapped[str] = mapped_column(String(10))
    requested_by: Mapped[int | None] = mapped_column(Integer, _user())
    created_at: Mapped[int] = mapped_column(Integer)
    last_message_at: Mapped[int | None] = mapped_column(Integer)
    a_read_id: Mapped[int | None] = mapped_column(Integer)
    b_read_id: Mapped[int | None] = mapped_column(Integer)
    # Someone who deleted the conversation doesn't see it until a new message.
    a_hidden: Mapped[int | None] = mapped_column(Integer)
    b_hidden: Mapped[int | None] = mapped_column(Integer)


class DmMessage(Base):
    __tablename__ = "dm_messages"
    __table_args__ = (Index("ix_dm_messages_conversation_id_id", "conversation_id", "id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    conversation_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("dm_conversations.id", ondelete="CASCADE")
    )
    sender_id: Mapped[int] = mapped_column(Integer, _user())
    sender_device_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("dm_devices.id", ondelete="SET NULL")
    )
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary)
    iv: Mapped[bytes] = mapped_column(LargeBinary)
    commitment: Mapped[bytes] = mapped_column(LargeBinary)
    # {device row id: {"epk": b64, "iv": b64, "wk": b64}}
    keys: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[int] = mapped_column(Integer)
