"""The public transparency report: how moderation is used, in numbers."""

import time
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.admin import chain
from app.admin.models import AdminAction

from .decisions import DECISIONS
from .models import OVERTURNED, PENDING, Appeal
from .rules import SITE_RULES

WINDOW_DAYS = 90


def report(db: Session) -> dict[str, Any]:
    """Actions by rule and kind, appeals, and how many were overturned, over 90 days."""
    since = int(time.time()) - WINDOW_DAYS * 86_400
    acted = (
        AdminAction.unix_timestamp > since,
        AdminAction.affected_user_id.is_not(None),
        AdminAction.action_type.in_(list(DECISIONS)),
    )
    by_rule = _counts(db, AdminAction.rule, acted)
    by_kind = _counts(db, AdminAction.action_type, acted)
    appeals = db.query(Appeal).join(AdminAction, AdminAction.id == Appeal.action_id).filter(*acted)
    entries, head = chain.head(db)
    return {
        "log_entries": entries,
        "log_head": head,
        "days": WINDOW_DAYS,
        "actions": sum(by_kind.values()),
        "by_rule": [{"label": r.title, "count": by_rule.get(r.key, 0)} for r in SITE_RULES]
        + [{"label": "No rule broken (labels and drafts)", "count": by_rule.get(None, 0)}],
        "by_action": [
            {"label": words, "count": by_kind[kind]}
            for kind, words in DECISIONS.items()
            if kind in by_kind
        ],
        "appeals": appeals.count(),
        "appeals_waiting": appeals.filter(Appeal.status == PENDING).count(),
        "appeals_overturned": appeals.filter(Appeal.status == OVERTURNED).count(),
        "appeals_by_same_moderator": appeals.filter(Appeal.same_moderator.is_(True)).count(),
    }


def _counts(db: Session, column: Any, where: tuple) -> dict[Any, int]:
    rows: Any = db.query(column, func.count(AdminAction.id)).filter(*where).group_by(column)
    return {key: int(n) for key, n in rows}
