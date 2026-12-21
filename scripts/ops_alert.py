"""Send an operations alert to Sentry, so it reaches a phone by email.

Used by scripts/uptime.py and scripts/backup.py. A desktop notification
only helps someone sitting at this machine; Sentry emails the owner about
every new issue. Each alert is grouped by its `key` (fingerprint), so a
recurring problem stays one issue, and a recovery is a separate info event.

Standard library only (the timers run outside the app's virtualenv), using
Sentry's envelope endpoint: https://develop.sentry.dev/sdk/envelopes/
"""

from __future__ import annotations

import json
import os
import time
import urllib.request
import uuid
from urllib.parse import urlsplit

DSN = os.environ.get("RADSHIFT_ALERT_DSN", "")
ENVIRONMENT = os.environ.get("RADSHIFT_ALERT_ENVIRONMENT", "local")


def envelope_url_and_auth(dsn: str) -> tuple[str, str]:
    """Where to post, and the auth header, from a DSN like https://key@host/project."""
    parts = urlsplit(dsn)
    if not (parts.scheme in ("https", "http") and parts.username and parts.path.strip("/")):
        raise ValueError("not a Sentry DSN")
    project = parts.path.strip("/").rsplit("/", 1)[-1]
    host = parts.hostname + (f":{parts.port}" if parts.port else "")
    url = f"{parts.scheme}://{host}/api/{project}/envelope/"
    auth = f"Sentry sentry_version=7, sentry_client=radshift-ops/1, sentry_key={parts.username}"
    return url, auth


def build_envelope(message: str, key: str, level: str, tags: dict[str, str], now: float) -> bytes:
    event_id = uuid.uuid4().hex
    event = {
        "event_id": event_id,
        "timestamp": now,
        "platform": "other",
        "level": level,
        "logger": "radshift.ops",
        "server_name": "radshift-ops",
        "environment": ENVIRONMENT,
        "message": {"formatted": message},
        "fingerprint": ["radshift-ops", key, level],
        "tags": {"source": "ops", "check": key, **tags},
    }
    lines = [
        {"event_id": event_id, "sent_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))},
        {"type": "event", "content_type": "application/json"},
        event,
    ]
    return ("\n".join(json.dumps(line) for line in lines) + "\n").encode()


def send(message: str, key: str, level: str = "error", tags: dict[str, str] | None = None,
         dsn: str = DSN, opener=urllib.request.urlopen) -> bool:  # fmt: skip
    """True if Sentry accepted it. Never raises: an alert must not crash a check."""
    if not dsn:
        return False
    try:
        url, auth = envelope_url_and_auth(dsn)
        body = build_envelope(message, key, level, tags or {}, time.time())
        request = urllib.request.Request(
            url,
            data=body,
            method="POST",
            headers={"Content-Type": "application/x-sentry-envelope", "X-Sentry-Auth": auth},
        )
        with opener(request, timeout=10) as response:  # nosec B310 - https DSN from config
            return 200 <= response.status < 300
    except Exception:  # noqa: BLE001 - reported by the caller's own exit status
        return False
