"""A chat's own rules, kept version by version.

Every removal, mute and ban cites a rule: one of the site's, or one of the
chat's that was already in force when the thing happened. A rule added
afterwards can't be used, so admins can't write one to fit.
"""

import secrets

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.auth.models import User
from app.moderation.rules import RULES_BY_KEY

from .access import latest_message_id, log_action, need_admin, now, say, tell_chat
from .constants import MAX_RULE_CHARS, MAX_RULES
from .models import GroupChat, GroupMember, GroupMessage, GroupRules

NOT_IN_FORCE = "That rule wasn't in force when this happened, so it can't be used"
UNKNOWN_RULE = "Pick one of the site's rules or one of this chat's"


def clean_rules(texts: list[str]) -> list[str]:
    cleaned = [" ".join(t.split()) for t in texts]
    cleaned = list(dict.fromkeys(t for t in cleaned if t))
    if len(cleaned) > MAX_RULES or any(len(t) > MAX_RULE_CHARS for t in cleaned):
        raise HTTPException(
            status_code=400,
            detail=f"Up to {MAX_RULES} rules of up to {MAX_RULE_CHARS} characters each",
        )
    return cleaned


def rules_row(chat: GroupChat, db: Session) -> GroupRules:
    return db.query(GroupRules).filter_by(chat_id=chat.id, version=chat.rules_version).one()


def current_rules(chat: GroupChat, db: Session) -> list[dict]:
    return list(rules_row(chat, db).rules)


def save_rules(chat: GroupChat, texts: list[str], db: Session, version: int) -> None:
    old = {} if version == 1 else {r["text"]: r["id"] for r in current_rules(chat, db)}
    rules = [{"id": old.get(t) or secrets.token_hex(4), "text": t} for t in clean_rules(texts)]
    db.add(GroupRules(chat_id=chat.id, version=version, rules=rules,
                      after_message=latest_message_id(chat.id, db), created_at=now()))  # fmt: skip
    chat.rules_version = version
    db.flush()


def change_rules(
    me: User, chat: GroupChat, member: GroupMember, texts: list[str], db: Session
) -> None:
    need_admin(member)
    if clean_rules(texts) == [r["text"] for r in current_rules(chat, db)]:
        return
    save_rules(chat, texts, db, chat.rules_version + 1)
    say(
        chat,
        f"{me.username} changed the rules. They apply from now on, not to anything before.",
        db,
    )
    log_action(chat.id, int(me.id), "change_rules", db)
    tell_chat(chat.id, db)
    db.commit()


def _in_force(chat_id: int, message_id: int, db: Session) -> list[dict]:
    """The rules as they stood when that message was sent."""
    row = (
        db.query(GroupRules)
        .filter(GroupRules.chat_id == chat_id, GroupRules.after_message < message_id)
        .order_by(GroupRules.version.desc())
        .first()
    )
    return list(row.rules) if row is not None else []


def last_moment(chat_id: int, user_id: int, member: GroupMember | None, db: Session) -> int:
    """The message this person's conduct is judged by: their latest, or where they came in."""
    said = (
        db.query(func.max(GroupMessage.id))
        .filter(GroupMessage.chat_id == chat_id, GroupMessage.sender_id == user_id)
        .scalar()
    )
    if said:
        return int(said)
    joined = [int(after) for c, after, _ in (member.history if member else []) if c == chat_id]
    return max(joined, default=0) + 1


def cite(chat: GroupChat, ref: str, message_id: int, db: Session) -> str:
    """The words to show for "site:spam" or "chat:<rule id>", if it applied to that message."""
    scope, _, key = ref.partition(":")
    if scope == "site" and key in RULES_BY_KEY:
        return f"Site rule: {RULES_BY_KEY[key].title}"
    if scope != "chat":
        raise HTTPException(status_code=400, detail=UNKNOWN_RULE)
    for number, rule in enumerate(_in_force(chat.id, message_id, db), start=1):
        if rule["id"] == key:
            return f"Rule {number}: {rule['text']}"
    if any(rule["id"] == key for rule in current_rules(chat, db)):
        raise HTTPException(status_code=400, detail=NOT_IN_FORCE)
    raise HTTPException(status_code=400, detail=UNKNOWN_RULE)
