"""Members overruling their admins, in chats bigger than VOTE_MIN_MEMBERS.

A vote can undo a ban, or take an admin's role away (never the owner's).
Only people who were in the chat before it opened can vote, so nobody can
pack the room. Which way anyone voted is never shown; the totals are, once
it's over.
"""

from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.auth.models import User
from app.notifications.service import give_notice

from .access import (
    active_members,
    locked_chat,
    log_action,
    member_count,
    member_of,
    now,
    say,
    tell_chat,
)
from .constants import (
    ACTIVE,
    FAILED,
    NO_ADMIN_SECONDS,
    OPEN,
    PASSED,
    ROLE_ADMIN,
    ROLE_MEMBER,
    SITE_DECISION,
    VOTE_MIN_BALLOTS,
    VOTE_MIN_MEMBERS,
    VOTE_OVERTURN_BAN,
    VOTE_REMOVE_ADMIN,
    VOTE_REPEAT_SECONDS,
    VOTE_SECONDS,
)
from .invites import invite_people
from .models import GroupBallot, GroupBan, GroupChat, GroupMember, GroupVote
from .moderation import _open_ban

QUESTIONS = {
    VOTE_OVERTURN_BAN: "undo {name}'s ban",
    VOTE_REMOVE_ADMIN: "remove {name} as admin",
}


def _vote_target(
    chat: GroupChat, kind: str, username: str, db: Session
) -> tuple[User, GroupBan | None]:
    them = db.query(User).filter_by(username=username).first()
    if them is None:
        raise HTTPException(status_code=404, detail="User not found")
    if kind == VOTE_REMOVE_ADMIN:
        theirs = member_of(chat.id, int(them.id), db)
        if theirs is None or theirs.status != ACTIVE or theirs.role != ROLE_ADMIN:
            raise HTTPException(status_code=400, detail="They're not an admin here")
        return them, None
    ban = (
        db.query(GroupBan)
        .filter_by(chat_id=chat.id, user_id=them.id, lifted_at=None)
        .order_by(GroupBan.id.desc())
        .first()
    )
    if ban is None:
        raise HTTPException(status_code=400, detail="They're not banned")
    if ban.by_site:
        raise HTTPException(status_code=403, detail=SITE_DECISION)
    return them, _open_ban(chat, ban.id, db)


def open_vote(me: User, chat: GroupChat, kind: str, username: str, db: Session) -> None:
    locked_chat(chat.id, db)
    if member_count(chat.id, db) <= VOTE_MIN_MEMBERS:
        raise HTTPException(
            status_code=400,
            detail=f"Votes are for chats of more than {VOTE_MIN_MEMBERS} people. "
            "In a smaller one, you can start your own version of the chat instead",
        )
    them, ban = _vote_target(chat, kind, username, db)
    recent = (
        db.query(GroupVote.id)
        .filter(
            GroupVote.chat_id == chat.id,
            GroupVote.kind == kind,
            GroupVote.target_user_id == them.id,
            GroupVote.opened_at > now() - VOTE_REPEAT_SECONDS,
            # A later ban is a new question.
            GroupVote.ban_id == (ban.id if ban is not None else None),
        )
        .first()
    )
    if recent is not None:
        raise HTTPException(status_code=409, detail="There was already a vote on that this month")
    db.add(
        GroupVote(
            chat_id=chat.id, kind=kind, target_user_id=them.id, opened_by=me.id,
            ban_id=ban.id if ban is not None else None, opened_at=now(),
            closes_at=now() + VOTE_SECONDS, status=OPEN,
        )
    )  # fmt: skip
    question = QUESTIONS[kind].format(name=them.username)
    say(chat, f"{me.username} opened a vote to {question}. It's open for 3 days.", db)
    tell_chat(chat.id, db)
    db.commit()


def cast(me: User, chat: GroupChat, vote_id: int, yes: bool, db: Session) -> None:
    locked_chat(chat.id, db)
    vote = db.query(GroupVote).filter_by(id=vote_id, chat_id=chat.id, status=OPEN).first()
    if vote is None or vote.closes_at <= now():
        raise HTTPException(status_code=404, detail="That vote is over")
    if int(me.id) not in _electorate(vote, db):
        raise HTTPException(status_code=403, detail="You joined after this vote opened")
    ballot = db.query(GroupBallot).filter_by(vote_id=vote.id, user_id=me.id).first()
    if ballot is None:
        db.add(GroupBallot(vote_id=vote.id, user_id=me.id, yes=yes))
    else:
        ballot.yes = yes
    db.flush()
    settle(vote, chat, db)
    tell_chat(chat.id, db)
    db.commit()


def _electorate(vote: GroupVote, db: Session) -> set[int]:
    return {m.user_id for m in active_members(vote.chat_id, db) if m.joined_at <= vote.opened_at}


def _count(vote: GroupVote, voters: set[int], db: Session) -> tuple[int, int]:
    ballots = db.query(GroupBallot).filter_by(vote_id=vote.id).all()
    counted = [b.yes for b in ballots if b.user_id in voters]
    return sum(counted), len(counted) - sum(counted)


def settle(vote: GroupVote, chat: GroupChat, db: Session) -> None:
    """Close the vote if its time is up or more than half of everyone agrees."""
    voters = _electorate(vote, db)
    yes, no = _count(vote, voters, db)
    won_early = yes * 2 > len(voters)
    if vote.status != OPEN or (vote.closes_at > now() and not won_early):
        return
    enough = yes + no >= max(VOTE_MIN_BALLOTS, -(-len(voters) // 4))
    passed = won_early or (enough and yes > no)
    vote.status = PASSED if passed else FAILED
    vote.yes, vote.no = yes, no
    them = db.get(User, vote.target_user_id)
    question = QUESTIONS[vote.kind].format(name=them.username if them else "someone")
    say(chat, f"The vote to {question} {'passed' if passed else 'failed'}, {yes} to {no}.", db)
    if passed:
        _carry_out(vote, chat, them, db)


def _carry_out(vote: GroupVote, chat: GroupChat, them: User | None, db: Session) -> None:
    log_action(chat.id, None, f"vote_{vote.kind}", db, target_user_id=vote.target_user_id)
    if vote.kind == VOTE_REMOVE_ADMIN:
        theirs = member_of(chat.id, vote.target_user_id, db)
        if theirs is not None and theirs.role == ROLE_ADMIN:
            theirs.role, theirs.no_admin_until = ROLE_MEMBER, now() + NO_ADMIN_SECONDS
    elif vote.ban_id is not None:
        ban = db.get(GroupBan, vote.ban_id)
        if ban is not None and ban.lifted_at is None:
            ban.lifted_at, ban.lifted_how = now(), "vote"
            db.flush()
            opener = db.get(User, vote.opened_by)
            if opener is not None and them is not None:
                invite_people(opener, chat, [str(them.username)], db)
    give_notice(db, vote.target_user_id, "chat_action", chat.id)


def settle_due(db: Session, chat_id: int | None = None) -> None:
    query = db.query(GroupVote).filter(GroupVote.status == OPEN, GroupVote.closes_at <= now())
    if chat_id is not None:
        query = query.filter(GroupVote.chat_id == chat_id)
    for vote in query.limit(100).all():
        chat = locked_chat(vote.chat_id, db)
        db.refresh(vote)
        if chat.ended_at is None:
            settle(vote, chat, db)
            tell_chat(chat.id, db)
        else:
            vote.status = FAILED
        db.commit()


def votes(me: User, chat: GroupChat, member: GroupMember, db: Session) -> list[dict]:
    settle_due(db, chat.id)
    rows: list[Any] = (
        db.query(GroupVote, User.username)
        .join(User, User.id == GroupVote.target_user_id)
        .filter(GroupVote.chat_id == chat.id)
        .order_by(GroupVote.id.desc())
        .limit(20)
        .all()
    )
    mine = {
        b.vote_id: b.yes
        for b in db.query(GroupBallot).filter(
            GroupBallot.user_id == me.id, GroupBallot.vote_id.in_([v.id for v, _ in rows])
        )
    }
    out = []
    for vote, name in rows:
        over = vote.status != OPEN
        out.append(
            {"id": vote.id, "kind": vote.kind, "target": name, "status": vote.status,
             "closes_at": vote.closes_at, "yes": vote.yes, "no": vote.no, "my_vote": mine.get(vote.id),
             "can_vote": not over and member.joined_at <= vote.opened_at}
        )  # fmt: skip
    return out
