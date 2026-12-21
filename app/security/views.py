"""Browsers report Content-Security-Policy violations here: /security.

The frontend's policy names this endpoint (report-uri and report-to). Each
report is logged as one structured event, with the page's path only (no
query string, which can carry tokens), so a report-only rollout shows what
the enforcing policy would block before it blocks anything.
"""

import json
import logging
from urllib.parse import urlsplit

from fastapi import APIRouter, Request, Response

security_router = APIRouter()
logger = logging.getLogger(__name__)

LOG_EVENT_CSP = "security.csp_violation"
MAX_BODY = 16 * 1024
MAX_REPORTS = 20


def _path(url: object) -> str:
    """A page or resource URL without its query or fragment."""
    if not isinstance(url, str) or not url:
        return ""
    if url in ("inline", "eval", "wasm-eval", "data", "blob", "self"):
        return url
    parts = urlsplit(url)
    return (
        f"{parts.scheme}://{parts.netloc}{parts.path}" if parts.netloc else parts.path or url[:40]
    )


def _reports(body: object) -> list[dict]:
    """Both formats: report-uri ({"csp-report": {...}}) and report-to ([{type, body}])."""
    if isinstance(body, dict) and isinstance(body.get("csp-report"), dict):
        r = body["csp-report"]
        return [
            {
                "directive": r.get("effective-directive") or r.get("violated-directive"),
                "blocked": r.get("blocked-uri"),
                "page": r.get("document-uri"),
                "source": r.get("source-file"),
                "line": r.get("line-number"),
                "disposition": r.get("disposition"),
            }
        ]
    if isinstance(body, list):
        out = []
        for item in body[:MAX_REPORTS]:
            if isinstance(item, dict) and item.get("type") == "csp-violation":
                b = item.get("body") or {}
                out.append(
                    {
                        "directive": b.get("effectiveDirective"),
                        "blocked": b.get("blockedURL"),
                        "page": b.get("documentURL"),
                        "source": b.get("sourceFile"),
                        "line": b.get("lineNumber"),
                        "disposition": b.get("disposition"),
                    }
                )
        return out
    return []


@security_router.post("/csp-report", status_code=204)
async def csp_report(request: Request) -> Response:
    raw = await request.body()
    if len(raw) <= MAX_BODY:
        try:
            body = json.loads(raw or b"null")
        except ValueError:
            body = None
        for report in _reports(body):
            logger.warning(
                LOG_EVENT_CSP,
                extra={
                    **{
                        k: str(v)[:200]
                        for k, v in report.items()
                        if k not in ("page", "blocked", "source")
                    },
                    "page": _path(report["page"]),
                    "blocked": _path(report["blocked"]),
                    "source": _path(report["source"]),
                },
            )
    # Always 204: a browser does nothing with the answer, and a bad report
    # shouldn't tell anyone how it was read.
    return Response(status_code=204)
