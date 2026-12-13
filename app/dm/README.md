# Direct messages: end-to-end encrypted

Decided 2026-12-13: DMs are end-to-end encrypted; group chats are not.

## What the server sees

- Who messaged whom, and when (needed to deliver and to stop spam).
- Each message's size, its ciphertext, and a commitment to its key.
- Each device's public key.

It never sees message text or any private key. Moderators see a DM only
when someone in the conversation reports it and reveals that one message.

## How a message is sent (all in the browser, WebCrypto)

1. Each device makes a P-256 key pair; the private key never leaves it
   (IndexedDB, non-extractable), unless the person makes a recovery backup.
2. The sender picks a fresh AES-256-GCM key K and encrypts {"t": text}
   with additional data `rs-dm-v1:<conversation id>:<sender id>`.
3. commitment = SHA-256("rs-dm-v1 key commitment" || K). This makes the
   message key-committing: no second key can be passed off as K.
4. For every device of both people (its own included), it wraps K the way
   HPKE (RFC 9180) does with DHKEM(P-256): a fresh ephemeral key pair,
   ECDH with the device key, HKDF-SHA256 (salt = ephemeral public key ||
   device public key, both uncompressed; info `rs-dm-v1 wrap:<device id>`),
   then AES-256-GCM with a fresh 12-byte IV and no additional data.
5. The server checks the wrapped keys cover exactly the devices both people
   have now; if not it answers 409 and the client fetches them again. A
   changed device list shows a warning in the conversation.

Byte-exact reference: tests/dm/e2e_client.py (Python) and
src/lib/dmCrypto.ts (browser) implement the same steps.

A recipient unwraps K, checks it against the commitment, then decrypts.

## Reports (message franking)

The reporter's browser sends K for the one message. The server checks
SHA-256(label || K) equals the commitment the sender stored, decrypts the
stored ciphertext with it, and files the report with that text as evidence.
A reporter can't fake what was said, and nothing else in the conversation
is revealed.

## Limits of this design (stated plainly)

- No forward secrecy: if a device's private key is stolen, past messages to
  it can be read. Signal's double ratchet or MLS fixes that; worth adopting
  when DMs grow (group chats are not encrypted, so MLS isn't needed there).
- The server could hand out a fake device key. The device-change warning
  and the safety code people can compare in person are the defence.
- A lost device without a recovery backup loses its history.
