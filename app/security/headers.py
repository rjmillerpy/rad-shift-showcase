"""Security headers on every API response (roadmap launch blocker 11).

Set by the app itself, so they hold whatever sits in front: nothing today,
the load balancer at go-live, Caddy in the TLS stack. Pure ASGI, so it also
covers streamed and error responses. A header the route already set wins:
a rendered widget sends its own Content-Security-Policy (its frame-ancestors
lets RadShift's pages embed it), so it gets no X-Frame-Options either.
"""

from starlette.types import ASGIApp, Message, Receive, Scope, Send

# For JSON and files: nothing in a response may run, load, or be framed.
API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"

ALWAYS: tuple[tuple[bytes, bytes], ...] = (
    # Ignored by browsers over plain HTTP; one year over HTTPS. No
    # includeSubDomains or preload until there is a real domain (go-live).
    (b"strict-transport-security", b"max-age=31536000"),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"strict-origin-when-cross-origin"),
    (b"cross-origin-opener-policy", b"same-origin"),
)

# The interactive API docs load their own scripts and styles.
DOCS_PATHS = ("/docs", "/redoc")


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        docs = str(scope.get("path", "")).startswith(DOCS_PATHS)

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                present = {name.lower() for name, _ in headers}
                headers += [(k, v) for k, v in ALWAYS if k not in present]
                if not docs and b"content-security-policy" not in present:
                    headers.append((b"content-security-policy", API_CSP.encode()))
                    if b"x-frame-options" not in present:
                        headers.append((b"x-frame-options", b"DENY"))
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_with_headers)
