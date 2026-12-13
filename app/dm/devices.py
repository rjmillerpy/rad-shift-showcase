"""Each person's devices (public keys) and their optional key backup."""

import time

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.auth.models import User

from .constants import MAX_DEVICES, TOO_MANY_DEVICES
from .franking import b64
from .models import DmDevice, DmKeyBackup


def active_devices(user_ids: list[int], db: Session) -> list[DmDevice]:
    return (
        db.query(DmDevice)
        .filter(DmDevice.user_id.in_(user_ids), DmDevice.revoked_at.is_(None))
        .order_by(DmDevice.id)
        .all()
    )


def device_out(device: DmDevice) -> dict:
    return {
        "id": device.id,
        "public_key": b64(bytes(device.public_key)),
        "created_at": device.created_at,
    }


def register(user: User, device_key: str, public_key: bytes, db: Session) -> DmDevice:
    """Add this browser's key. The same name with a new key replaces the old key."""
    existing = db.query(DmDevice).filter_by(user_id=user.id, device_key=device_key).first()
    if (
        existing is not None
        and existing.revoked_at is None
        and bytes(existing.public_key) == public_key
    ):
        return existing
    live = [d for d in active_devices([int(user.id)], db) if d.device_key != device_key]
    if len(live) >= MAX_DEVICES:
        raise HTTPException(status_code=409, detail=TOO_MANY_DEVICES)
    now = int(time.time())
    if existing is not None:
        # A new key under an old name is a new device to everyone else.
        existing.device_key = f"{existing.device_key[:40]}~{existing.id}"
        existing.revoked_at = existing.revoked_at or now
        db.flush()
    device = DmDevice(user_id=user.id, device_key=device_key, public_key=public_key, created_at=now)
    db.add(device)
    db.commit()
    return device


def revoke(user: User, device_id: int, db: Session) -> bool:
    device = db.query(DmDevice).filter_by(id=device_id, user_id=user.id, revoked_at=None).first()
    if device is None:
        return False
    device.revoked_at = int(time.time())
    db.commit()
    return True


def save_backup(
    user: User, blob: bytes, salt: bytes, iv: bytes, iterations: int, db: Session
) -> None:
    backup = db.get(DmKeyBackup, user.id)
    if backup is None:
        backup = DmKeyBackup(user_id=user.id)
        db.add(backup)
    backup.blob, backup.salt, backup.iv = blob, salt, iv
    backup.iterations, backup.updated_at = iterations, int(time.time())
    db.commit()


def backup_out(user: User, db: Session) -> dict | None:
    backup = db.get(DmKeyBackup, user.id)
    if backup is None:
        return None
    return {
        "blob": b64(bytes(backup.blob)),
        "salt": b64(bytes(backup.salt)),
        "iv": b64(bytes(backup.iv)),
        "iterations": backup.iterations,
        "updated_at": backup.updated_at,
    }


def delete_backup(user: User, db: Session) -> None:
    db.query(DmKeyBackup).filter_by(user_id=user.id).delete()
    db.commit()
