"""What moderators decided about you, and your one appeal of each decision."""

import time
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.admin.models import AdminAction
from app.auth.models import User

from .models import PENDING, Appeal
from .rules import rule_title

# Every decision someone is told about and can appeal, in the words they see.
# An action type missing here can't be appealed, so a test checks that each
# one that names an affected person is listed.
DECISIONS = {
    "delete_post": "Your post was removed",
    "set_content_warning": "The content warning on your post was changed",
    "set_ai_label": "The AI label on your post was changed",
    "set_blackpill": "The blackpill label on your post was changed",
    "remove_community_note": "Your community note was removed",
    "unpublish_blog": "Your blog post was unpublished",
    "review_blog_reject": "Your blog post was sent back to your drafts",
    "remove_profile_picture": "Your profile picture was removed",
    "remove_profile_banner": "Your profile banner was removed",
    "remove_profile_canvas": "Your profile layout was removed",
    "remove_story": "Your story was removed",
    "remove_chat_message": "Your message in a group chat was removed",
    "remove_from_chat": "You were removed from a group chat for 30 days",
    "remove_chat_admin": "Your admin role in a group chat was taken away",
    "close_chat": "A group chat you own was closed",
    "suspend_user": "Your account was suspended",
    "ban_user": "Your account was banned permanently",
}
APPEAL_DAYS = 180


def my_decisions(user: User, db: Session) -> list[dict[str, Any]]:
    """Newest first. The moderator isn't named; the rule and the reason are."""
    rows: list[Any] = (
        db.query(AdminAction, Appeal)
        .outerjoin(Appeal, Appeal.action_id == AdminAction.id)
        .filter(
            AdminAction.affected_user_id == user.id, AdminAction.action_type.in_(list(DECISIONS))
        )
        .order_by(AdminAction.id.desc())
        .limit(100)
        .all()
    )
    return [
        {
            "id": action.id,
            "what": DECISIONS[action.action_type],
            "about": (action.action_metadata or {}).get("about"),
            "until": (action.action_metadata or {}).get("until"),
            "rule": rule_title(action.rule),
            "reason": action.reason,
            "decided_at": action.unix_timestamp,
            "can_appeal": appeal is None and _in_time(action),
            "appeal": None
            if appeal is None
            else {"status": appeal.status, "text": appeal.text, "note": appeal.note},
        }
        for action, appeal in rows
    ]


def _in_time(action: AdminAction) -> bool:
    return bool(int(action.unix_timestamp or 0) > time.time() - APPEAL_DAYS * 86_400)


def appeal(user: User, action_id: int, text: str, db: Session) -> None:
    action = db.query(AdminAction).filter_by(id=action_id, affected_user_id=user.id).first()
    if action is None or action.action_type not in DECISIONS:
        raise HTTPException(status_code=404, detail="Decision not found")
    if db.query(Appeal.id).filter_by(action_id=action_id).first() is not None:
        raise HTTPException(status_code=409, detail="You've already appealed this decision")
    if not _in_time(action):
        raise HTTPException(
            status_code=400, detail=f"Appeals are open for {APPEAL_DAYS} days after a decision"
        )
    db.add(
        Appeal(
            action_id=action_id, user_id=user.id, text=text, status=PENDING,
            created_at=int(time.time()),
        )
    )  # fmt: skip
    db.commit()
