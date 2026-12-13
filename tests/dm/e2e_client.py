"""What a browser does with DMs, in Python: the tests' client, and a spec of the format.

The frontend (src/lib/dmCrypto.ts) must produce bytes these functions accept,
and the reverse; the frontend's __tests__/lib/test_dmCrypto decrypts a message made here (dmVector.json).
"""

import base64
import json
import os
from dataclasses import dataclass, field

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from app.dm.franking import additional_data, commitment_of

WRAP_INFO = b"rs-dm-v1 wrap:"


def b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


def unb64(text: str) -> bytes:
    return base64.b64decode(text)


def raw_public(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)


def _kek(shared: bytes, epk: bytes, device_public: bytes, device_id: int) -> bytes:
    return HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=epk + device_public,
        info=WRAP_INFO + str(device_id).encode(),
    ).derive(shared)


def wrap(content_key: bytes, device_id: int, device_public: bytes) -> dict:
    eph = ec.generate_private_key(ec.SECP256R1())
    epk = raw_public(eph)
    peer = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), device_public)
    kek = _kek(eph.exchange(ec.ECDH(), peer), epk, device_public, device_id)
    iv = os.urandom(12)
    return {"epk": b64(epk), "iv": b64(iv), "wk": b64(AESGCM(kek).encrypt(iv, content_key, None))}


def unwrap(wrapped: dict, device_id: int, private: ec.EllipticCurvePrivateKey) -> bytes:
    epk = unb64(wrapped["epk"])
    peer = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), epk)
    kek = _kek(private.exchange(ec.ECDH(), peer), epk, raw_public(private), device_id)
    return AESGCM(kek).decrypt(unb64(wrapped["iv"]), unb64(wrapped["wk"]), None)


@dataclass
class Device:
    private: ec.EllipticCurvePrivateKey = field(
        default_factory=lambda: ec.generate_private_key(ec.SECP256R1())
    )
    name: str = field(default_factory=lambda: base64.urlsafe_b64encode(os.urandom(18)).decode())
    id: int = 0

    def register(self, client, headers) -> "Device":
        resp = client.put(
            "/dm/devices",
            json={"device_key": self.name, "public_key": b64(raw_public(self.private))},
            headers=headers,
        )
        assert resp.status_code == 200, resp.text
        self.id = resp.json()["id"]
        return self


def encrypt(
    text: str, conversation_id: int, sender_id: int, sender_device: int, devices: list[dict]
) -> tuple[dict, bytes]:
    """(request body, the message key) for a message to every listed device."""
    key = AESGCM.generate_key(bit_length=256)
    iv = os.urandom(12)
    body = json.dumps({"t": text}).encode()
    ciphertext = AESGCM(key).encrypt(iv, body, additional_data(conversation_id, sender_id))
    keys = {str(d["id"]): wrap(key, d["id"], unb64(d["public_key"])) for d in devices}
    return {
        "device_id": sender_device,
        "ciphertext": b64(ciphertext),
        "iv": b64(iv),
        "commitment": b64(commitment_of(key)),
        "keys": keys,
    }, key


def decrypt(message: dict, conversation_id: int, device: Device) -> str:
    key = unwrap(message["key"], device.id, device.private)
    assert commitment_of(key) == unb64(message["commitment"]), "key doesn't match its commitment"
    plain = AESGCM(key).decrypt(
        unb64(message["iv"]),
        unb64(message["ciphertext"]),
        additional_data(conversation_id, message["sender_id"]),
    )
    return json.loads(plain)["t"]
