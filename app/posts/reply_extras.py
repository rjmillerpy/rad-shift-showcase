"""What a reply can carry besides its words (Thinking-first Phase 2).

A reply may say what it is doing (its intent: asking, adding, pushing back,
joking) and point at where it comes from (its source: a link, or a passage
quoted word for word from the post it answers). Both are optional and only
replies have them.

A link is stored as its address and its domain; nothing is fetched from it,
so a reply can't make the server visit a page. A quote must appear in the
post it answers, so a reply can't put words in someone's mouth.
"""

from typing import Literal
from urllib.parse import urlsplit

from fastapi import HTTPException

from app.posts.models import PostModel

ReplyIntent = Literal["asking", "adding", "pushing_back", "joking"]

MAX_SOURCE_URL_LENGTH = 2048
MAX_SOURCE_QUOTE_LENGTH = 280


def _squashed(text: str) -> str:
    """Runs of whitespace as one space, so a quote matches across line breaks."""
    return " ".join(text.split())


def _link(url: str) -> dict[str, str]:
    url = url.strip()
    if len(url) > MAX_SOURCE_URL_LENGTH or any(c.isspace() or ord(c) < 32 for c in url):
        raise HTTPException(status_code=422, detail="that link doesn't look right")
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    # A web page by name only: no other schemes, no user:password@ in front
    # of the host (which can make a link look like it goes somewhere else).
    if parts.scheme not in ("http", "https") or not host or "@" in parts.netloc:
        raise HTTPException(status_code=422, detail="that link doesn't look right")
    return {"kind": "link", "url": url, "domain": host.removeprefix("www.")}


def _quote(quote: str, parent: PostModel | None) -> dict[str, str]:
    quote = quote.strip()
    if not quote or len(quote) > MAX_SOURCE_QUOTE_LENGTH:
        raise HTTPException(status_code=422, detail="quotes can be up to 280 characters")
    if parent is None or _squashed(quote) not in _squashed(str(parent.text or "")):
        raise HTTPException(status_code=400, detail="that quote isn't in the post")
    return {"kind": "quote", "text": quote}


def reply_extras(
    *,
    intent: ReplyIntent | None,
    source_url: str | None,
    source_quote: str | None,
    parent: PostModel | None,
    is_reply: bool,
) -> tuple[str | None, dict[str, str] | None]:
    """The reply's intent and source as stored, or an error for the composer to show."""
    url = (source_url or "").strip()
    quote = (source_quote or "").strip()
    if not (intent or url or quote):
        return None, None
    if parent is None or not is_reply:
        raise HTTPException(status_code=400, detail="only replies can have a source or tag")
    if url and quote:
        raise HTTPException(status_code=400, detail="pick a link or a quote, not both")
    source = _link(url) if url else _quote(quote, parent) if quote else None
    return intent, source
