"""Rate-limit policies: how many requests a client may make per window.

Counters live in Postgres (app/ratelimit/service.py), so every API replica
shares them: per-process counters would let a client make the limit times
the number of replicas.
"""

from dataclasses import dataclass

# Off only when this is "false" (any case): tests, or an emergency.
RATE_LIMITS_ENABLED_ENV_VAR = "RATE_LIMITS_ENABLED"
# Counter rows older than this are deleted as new windows open.
STALE_WINDOW_SECONDS = 24 * 3600

MINUTE = 60
HOUR = 3600


@dataclass(frozen=True)
class Policy:
    name: str
    limit: int
    window_seconds: int
    # True: keyed by the signed-in user (else the IP). False: always the IP,
    # for paths used before signing in.
    per_user: bool


LOGIN = Policy("login", limit=10, window_seconds=MINUTE, per_user=False)
PROMOTE_ADMIN = Policy("promote-admin", limit=5, window_seconds=HOUR, per_user=False)
# A page load can renew a token, and a household shares one address.
REFRESH = Policy("refresh", limit=120, window_seconds=MINUTE, per_user=False)
# Guessing a password or link, or filling someone's inbox, has to be slow.
ACCOUNT_CHANGE = Policy("account-change", limit=10, window_seconds=HOUR, per_user=False)
SIGNUP = Policy("signup", limit=5, window_seconds=HOUR, per_user=False)
RESEND_VERIFICATION = Policy("resend-verification", limit=3, window_seconds=HOUR, per_user=False)
# A game may save often (radshift.storage).
WIDGET_STORAGE = Policy("widget-storage", limit=300, window_seconds=MINUTE, per_user=True)
# Its own counter: talking in a group chat shouldn't use up everything else.
GROUP_MESSAGE = Policy("group-message", limit=60, window_seconds=MINUTE, per_user=True)
WRITE = Policy("write", limit=60, window_seconds=MINUTE, per_user=True)
# Writing a community note is slow work worth a few a day; X caps new writers lower still.
COMMUNITY_NOTE = Policy("community-note", limit=20, window_seconds=24 * HOUR, per_user=True)

# (method, route template) -> policy; any other write gets WRITE, reads none.
# Browsers send these by themselves; a page full of violations sends many.
# Each real trends refresh calls every outside source; the cooldown in
# app/trends/service.py does the rest.
TRENDS_REFRESH = Policy("trends-refresh", limit=10, window_seconds=HOUR, per_user=False)
CSP_REPORT = Policy("csp-report", limit=120, window_seconds=MINUTE, per_user=False)

ROUTE_POLICIES: dict[tuple[str, str], Policy] = {
    ("POST", "/security/csp-report"): CSP_REPORT,
    ("POST", "/auth/login"): LOGIN,
    ("POST", "/auth/login/code"): LOGIN,
    ("POST", "/auth/two-step/start"): ACCOUNT_CHANGE,
    ("POST", "/auth/two-step/confirm"): ACCOUNT_CHANGE,
    ("POST", "/auth/two-step/backup-codes"): ACCOUNT_CHANGE,
    ("POST", "/auth/two-step/off"): ACCOUNT_CHANGE,
    ("POST", "/auth/promote-admin"): PROMOTE_ADMIN,
    ("POST", "/auth/signup"): SIGNUP,
    ("POST", "/auth/refresh"): REFRESH,
    ("POST", "/auth/forgot-password"): ACCOUNT_CHANGE,
    ("POST", "/auth/reset-password"): ACCOUNT_CHANGE,
    ("PUT", "/auth/password"): ACCOUNT_CHANGE,
    ("POST", "/auth/email"): ACCOUNT_CHANGE,
    ("POST", "/auth/email/confirm"): ACCOUNT_CHANGE,
    ("POST", "/auth/resend-verification"): RESEND_VERIFICATION,
    ("PUT", "/widgets/{widget_id}/storage/{key}"): WIDGET_STORAGE,
    ("DELETE", "/widgets/{widget_id}/storage/{key}"): WIDGET_STORAGE,
    ("POST", "/notes/posts/{post_id}"): COMMUNITY_NOTE,
    ("POST", "/groups/{chat_id}/messages"): GROUP_MESSAGE,
    ("POST", "/trends/refresh"): TRENDS_REFRESH,
}
WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
