"""Error tracking with Sentry (roadmap item 25).

Off unless SENTRY_DSN is set, so tests, CI and e2e never send anything.
When on, the SDK's FastAPI integration reports unhandled exceptions and 5xx
HTTPExceptions, and records logged at ERROR become events too. Each event
is tagged with the request id (app/logs/middleware.py) and, when the request
is traced, its trace id, so an issue in Sentry leads to the same request's
lines in Loki and its trace in Tempo. No personal data is sent:
no IP addresses, cookies, tokens or request bodies, and no stack frame
variables (they hold the raw headers).
"""

import logging
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import sentry_sdk
import structlog
from sentry_sdk.integrations.logging import ignore_logger
from sentry_sdk.transport import Transport
from sentry_sdk.types import Event, Hint

from app.tracing.context import current_trace_ids

from .constants import (
    DEFAULT_ENVIRONMENT,
    DEFAULT_TRACES_SAMPLE_RATE,
    IGNORED_LOGGERS,
    REQUEST_ID_TAG,
)

logger = logging.getLogger(__name__)


class ErrorTrackingConfigError(ValueError):
    """SENTRY_TRACES_SAMPLE_RATE isn't a number from 0 to 1."""


def traces_sample_rate(value: str | None) -> float:
    """Parse SENTRY_TRACES_SAMPLE_RATE (unset or empty: the default)."""
    if not value:
        return DEFAULT_TRACES_SAMPLE_RATE
    try:
        rate = float(value)
    except ValueError as err:
        raise ErrorTrackingConfigError(
            f"traces sample rate must be a number, not {value!r}"
        ) from err
    if not 0.0 <= rate <= 1.0:
        raise ErrorTrackingConfigError(f"traces sample rate must be from 0 to 1, not {rate}")
    return rate


# What the events say instead of this machine's hostname (which can carry a
# person's name) and instead of query values (email links carry one-time
# tokens: /auth/verify?token=..., reset-password).
SERVER_NAME = "radshift-backend"
REMOVED = "[removed]"


def _without_query_values(url_or_query: str) -> str:
    """Keep the parameter names (useful for debugging), drop every value."""
    if "?" in url_or_query or "://" in url_or_query:
        parts = urlsplit(url_or_query)
        return urlunsplit(parts._replace(query=_without_query_values(parts.query), fragment=""))
    pairs = parse_qsl(url_or_query, keep_blank_values=True)
    return urlencode([(name, REMOVED) for name, _ in pairs], safe="[]")


def _scrub(event: Event) -> Event:
    request = event.get("request") or {}
    if request.get("query_string"):
        request["query_string"] = _without_query_values(str(request["query_string"]))
    if request.get("url"):
        request["url"] = _without_query_values(str(request["url"]))
    crumbs = event.get("breadcrumbs")
    for crumb in crumbs.get("values", []) if isinstance(crumbs, dict) else []:
        data = crumb.get("data") or {}
        if isinstance(data.get("url"), str):
            data["url"] = _without_query_values(data["url"])
        if data.get("http.query"):
            data["http.query"] = _without_query_values(str(data["http.query"]))
    event["server_name"] = SERVER_NAME
    return event


def _before_send(event: Event, hint: Hint) -> Event:
    return _scrub(_tag_request_and_trace(event, hint))


def _tag_request_and_trace(event: Event, hint: Hint) -> Event:
    tags = event.setdefault("tags", {})
    request_id = structlog.contextvars.get_contextvars().get(REQUEST_ID_TAG)
    if request_id is not None:
        tags[REQUEST_ID_TAG] = request_id
    # The trace in Tempo, when the request is traced (app/tracing/).
    tags.update(current_trace_ids())
    return event


def configure_error_tracking(
    dsn: str | None,
    environment: str | None = None,
    release: str | None = None,
    sample_rate: float = DEFAULT_TRACES_SAMPLE_RATE,
    transport: type[Transport] | None = None,
) -> bool:
    """Start the Sentry SDK if a DSN is set; returns whether it is on.

    With no `release`, the SDK reads SENTRY_RELEASE (set in the image).
    `transport` replaces the network sender (tests capture events with it).
    """
    if not dsn:
        logger.info("Error tracking off (no SENTRY_DSN)")
        return False
    for name in IGNORED_LOGGERS:
        ignore_logger(name)
    sentry_sdk.init(
        dsn=dsn,
        environment=environment or DEFAULT_ENVIRONMENT,
        release=release or None,
        traces_sample_rate=sample_rate,
        # No send_default_pii (deprecated in 2.74): left unset, the SDK
        # sends no user info, cookies or bodies in the request it reports.
        # Stack frames' local variables are a separate path: they hold the
        # raw ASGI headers (Authorization tokens, cookies, client IPs) and
        # are sent unfiltered, so they stay off.
        include_local_variables=False,
        before_send=_before_send,
        server_name=SERVER_NAME,
        transport=transport,
    )
    logger.info("Error tracking on", extra={"environment": environment or DEFAULT_ENVIRONMENT})
    return True
