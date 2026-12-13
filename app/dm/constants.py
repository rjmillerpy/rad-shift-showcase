"""End-to-end encrypted direct messages: the format and its limits.

The design (what the server can and can't see) is in README.md beside this.
"""

PROTOCOL = "rs-dm-v1"
MAX_DEVICES = 5
DEVICE_ID_PATTERN = r"^[A-Za-z0-9_-]{16,64}$"
P256_PUBLIC_KEY_BYTES = 65  # uncompressed point: 0x04 || X || Y
AES_KEY_BYTES = 32
IV_BYTES = 12
COMMITMENT_BYTES = 32
WRAPPED_KEY_BYTES = AES_KEY_BYTES + 16  # the key plus its GCM tag
MAX_TEXT_CHARS = 2_000
# The encrypted body: {"t": text} as JSON, at most 4 bytes a character, plus the tag.
MAX_CIPHERTEXT_BYTES = 8 + MAX_TEXT_CHARS * 4 + 16
MAX_BACKUP_BYTES = 4_096
MIN_BACKUP_ITERATIONS = 600_000
MESSAGES_PAGE = 50
# Until someone accepts a message request, the sender can send this many.
MAX_REQUEST_MESSAGES = 3

STATUS_ACTIVE = "active"
STATUS_REQUEST = "request"

COMMIT_LABEL = b"rs-dm-v1 key commitment"

NOT_FOUND = "Conversation not found"
CANT_MESSAGE = "You can't message this account"
MINOR_NEEDS_FOLLOW = "They can get messages only from people they follow"
DEVICES_CHANGED = "Their devices changed: fetch them again and re-encrypt"
TOO_MANY_DEVICES = (
    f"You can use encrypted messages on up to {MAX_DEVICES} devices: remove one first"
)
REQUEST_LIMIT = f"Wait for them to accept: you can send {MAX_REQUEST_MESSAGES} messages until then"
NO_DEVICE = "Set up encrypted messages on this device first"
BAD_KEY = "That key doesn't open this message"
