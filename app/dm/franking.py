"""Checks the server can make without reading messages: key formats, and reports.

A report reveals one message's key. verify_report checks it against the
commitment stored when the message was sent, then decrypts that message:
the result is exactly what the sender sent.
"""

import base64
import binascii
import hashlib
import hmac
import json

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .constants import AES_KEY_BYTES, COMMIT_LABEL, MAX_TEXT_CHARS, PROTOCOL


def b64decode(value: str, size: int | None = None, max_size: int | None = None) -> bytes | None:
    """Standard or URL-safe base64; None if malformed or the wrong size."""
    try:
        text = value.replace("-", "+").replace("_", "/")
        raw = base64.b64decode(text + "=" * (-len(text) % 4), validate=True)
    except (binascii.Error, ValueError):
        return None
    if size is not None and len(raw) != size:
        return None
    if max_size is not None and len(raw) > max_size:
        return None
    return raw


def b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


def valid_public_key(raw: bytes) -> bool:
    """An uncompressed P-256 point that is on the curve."""
    if len(raw) != 65 or raw[0] != 4:
        return False
    try:
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw)
    except ValueError:
        return False
    return True


def commitment_of(key: bytes) -> bytes:
    return hashlib.sha256(COMMIT_LABEL + key).digest()


def additional_data(conversation_id: int, sender_id: int) -> bytes:
    return f"{PROTOCOL}:{conversation_id}:{sender_id}".encode()


def verify_report(
    key: bytes,
    commitment: bytes,
    iv: bytes,
    ciphertext: bytes,
    conversation_id: int,
    sender_id: int,
) -> str | None:
    """The message's text if `key` is the one the sender committed to, else None."""
    if len(key) != AES_KEY_BYTES or not hmac.compare_digest(commitment_of(key), commitment):
        return None
    try:
        plain = AESGCM(key).decrypt(iv, ciphertext, additional_data(conversation_id, sender_id))
        text = json.loads(plain.decode())["t"]
    except (InvalidTag, ValueError, KeyError, TypeError, UnicodeDecodeError):
        return None
    return text[:MAX_TEXT_CHARS] if isinstance(text, str) else None
