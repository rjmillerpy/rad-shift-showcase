"""RadShift's own widgets, published to the store (product roadmap, Phase 4).

Run on every start (scripts/prepare_db.py), so a new or edited widget ships
with the code. A widget that fails the security scan is never published, and one
with anything flagged waits for an admin, like everyone else's.
An admin's decision stands: one that was suspended or rejected stays that way.
A widget marked for manual review (MANUAL_REVIEW, as Freedoom is: the scanner
can't read WebAssembly) always waits for an admin, and so does every change
to it.
"""

import logging
import secrets
import time
from typing import cast

from sqlalchemy.orm import Session

from app.auth.models import User

from .freedoom_catalog import FREEDOOM_WIDGETS
from .gadgets_catalog import GADGET_WIDGETS
from .games_catalog import GAME_WIDGETS
from .models import Widget
from .of_the_day import OF_THE_DAY_WIDGETS
from .service import compile_widget, scan_widget

logger = logging.getLogger(__name__)

# The space matters: signup refuses it (USERNAME_PATTERN), so nobody can have
# registered this name and own the catalog.
CATALOG_USERNAME = "RadShift Widgets"
CATALOG_KEY = "catalog_key"  # in Widget.config
CATALOG: list[dict] = [*OF_THE_DAY_WIDGETS, *GADGET_WIDGETS, *GAME_WIDGETS, *FREEDOOM_WIDGETS]
# A catalog entry key: true means an admin reviews it, whatever the scan says.
MANUAL_REVIEW = "manual_review"
_COPIED_FIELDS = (
    "title",
    "description",
    "category",
    "icon_emoji",
    "tags",
    "default_height",
    "code",
)


def publish_catalog(db: Session) -> int:
    """Add new catalog widgets and update changed ones. Returns how many changed."""
    author_id = _catalog_author(db)
    existing = {
        cast(dict, widget.config or {}).get(CATALOG_KEY): widget
        for widget in db.query(Widget).filter(Widget.author_id == author_id)
    }
    changed = sum(_publish(entry, existing.get(entry["key"]), author_id, db) for entry in CATALOG)
    db.commit()
    if changed:
        logger.info("Catalog: published or updated %d widgets", changed)
    return changed


def _publish(entry: dict, widget: Widget | None, author_id: int, db: Session) -> bool:
    if widget is not None and all(getattr(widget, f) == entry[f] for f in _COPIED_FIELDS):
        return False
    now = int(time.time())
    if widget is None:
        widget = Widget(
            author_id=author_id,
            config={CATALOG_KEY: entry["key"]},
            language="html",
            created_at=now,
            published_at=now,
        )
        db.add(widget)
    for field in _COPIED_FIELDS:
        setattr(widget, field, entry[field])
    widget.updated_at = now  # type: ignore[assignment]
    scan = scan_widget(widget)
    if not scan["passed"]:
        widget.status = "rejected"  # type: ignore[assignment]
        logger.error("Catalog widget %s failed the security scan", entry["key"])
    elif entry.get(MANUAL_REVIEW):
        if widget.status not in ("rejected", "suspended"):
            widget.status = "submitted"  # type: ignore[assignment]
    elif widget.reviewed_by is None or widget.status == "approved":
        widget.status = "submitted" if scan["issues"] else "approved"  # type: ignore[assignment]
    widget.html_output = compile_widget(widget)  # type: ignore[assignment]
    return True


def _catalog_author(db: Session) -> int:
    author = db.query(User).filter(User.username == CATALOG_USERNAME).first()
    if author is None:
        author = User(username=CATALOG_USERNAME, email=None, email_verified=True)
        # nosemgrep: python.django.security.audit.unvalidated-password.unvalidated-password - 32 random bytes, never shown; not Django
        author.set_password(secrets.token_urlsafe(32))
        db.add(author)
        db.flush()
    return cast(int, author.id)
