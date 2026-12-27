"""One letter over (slice 3): an original, untimed game for two members.

Someone names a partner and an opening four-letter word; the partner accepts
or declines quietly. Accepting posts one card in the chat, from whoever asked.
Players take turns changing exactly one letter (or passing); the game judges
only length and the one-letter rule, never vocabulary. A move changes the card
in place: no new message, no notification, and the chat's order stays put.
Either player can end it whenever they like.
"""

import string
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.auth.models import User
from app.blocks.service import is_blocked

from .access import member_of, now, tell_chat
from .announce import need_poster
from .constants import (
    ACTIVE,
    GAME_ASK_DAYS,
    GAME_ASKED,
    GAME_DECLINED,
    GAME_ENDED,
    GAME_NOT_FOUND,
    GAME_ON,
    GAME_WORD_LENGTH,
    KIND_GAME,
)
from .game_out import current_word
from .messages import check_muted
from .models import GroupChat, GroupGame, GroupMember, GroupMessage
from .tools import need_tool

ASK_SECONDS = GAME_ASK_DAYS * 86_400
MAX_ASKED = 5  # open asks one person may have in a chat
PICK_SOMEONE = "Pick someone else in this chat"


def clean_word(word: str | None) -> str:
    cleaned = (word or "").strip().lower()
    if len(cleaned) != GAME_WORD_LENGTH or any(c not in string.ascii_lowercase for c in cleaned):
        raise HTTPException(status_code=400, detail=f"A word of {GAME_WORD_LENGTH} letters, a to z")
    return cleaned


def one_letter_apart(old: str, new: str) -> bool:
    return len(old) == len(new) and sum(a != b for a, b in zip(old, new, strict=True)) == 1


def _fresh(game: GroupGame) -> bool:
    return game.created_at > now() - ASK_SECONDS


def ask(me: User, chat: GroupChat, member: GroupMember, partner_name: str, word: str, db: Session) -> GroupGame:  # fmt: skip
    need_tool(chat.id, "games", db)
    check_muted(member)
    need_poster(chat, me, db)
    opening = clean_word(word)
    partner = db.query(User).filter_by(username=partner_name).first()
    seat = member_of(chat.id, int(partner.id), db) if partner is not None else None
    if (
        partner is None
        or partner.id == me.id
        or seat is None
        or seat.status != ACTIVE
        or is_blocked(int(me.id), int(partner.id), db)
    ):
        raise HTTPException(
            status_code=400, detail=PICK_SOMEONE
        )  # never says why: could be a block
    open_asks = [
        g
        for g in db.query(GroupGame).filter_by(chat_id=chat.id, started_by=me.id, status=GAME_ASKED)
        if _fresh(g)
    ]
    if any(g.partner == partner.id for g in open_asks):
        raise HTTPException(status_code=400, detail="You've already asked them; give them time")
    if len(open_asks) >= MAX_ASKED:
        raise HTTPException(status_code=429, detail=f"{MAX_ASKED} open asks at a time")
    game = GroupGame(
        chat_id=chat.id, started_by=me.id, partner=partner.id, status=GAME_ASKED,
        opening=opening, moves=[], turn=None, created_at=now(),
    )  # fmt: skip
    db.add(game)
    db.flush()
    tell_chat(chat.id, db)  # so the partner's quiet notice appears; no notification
    db.commit()
    return game


def _game(chat: GroupChat, game_id: int, db: Session, lock: bool = False) -> GroupGame:
    query = db.query(GroupGame).filter_by(id=game_id, chat_id=chat.id)
    found = (query.with_for_update() if lock else query).first()
    if found is None:
        raise HTTPException(status_code=404, detail=GAME_NOT_FOUND)
    return found


def _asked_of_me(me: User, chat: GroupChat, game_id: int, db: Session) -> GroupGame:
    game = _game(chat, game_id, db, lock=True)
    if game.partner != me.id or game.status != GAME_ASKED or not _fresh(game):
        raise HTTPException(status_code=404, detail=GAME_NOT_FOUND)
    return game


def accept(me: User, chat: GroupChat, member: GroupMember, game_id: int, db: Session) -> GroupMessage:  # fmt: skip
    need_tool(chat.id, "games", db)
    check_muted(member)
    game = _asked_of_me(me, chat, game_id, db)
    starter = member_of(chat.id, game.started_by, db)
    if starter is None or starter.status != ACTIVE:
        game.status = GAME_DECLINED
        db.commit()
        raise HTTPException(status_code=404, detail=GAME_NOT_FOUND)
    message = GroupMessage(
        chat_id=chat.id, sender_id=game.started_by, kind=KIND_GAME, text=game.opening,
        created_at=now(),
    )  # fmt: skip
    db.add(message)
    db.flush()
    chat.last_message_at = message.created_at
    game.message_id, game.status, game.turn = message.id, GAME_ON, int(me.id)
    tell_chat(chat.id, db)
    db.commit()
    return message


def decline(me: User, chat: GroupChat, game_id: int, db: Session) -> None:
    """Quiet: nobody is told. Whoever asked sees it as declined in their own list."""
    game = _asked_of_me(me, chat, game_id, db)
    game.status = GAME_DECLINED
    db.commit()


def _playing(me: User, chat: GroupChat, game_id: int, db: Session) -> GroupGame:
    game = _game(chat, game_id, db, lock=True)
    if me.id not in (game.started_by, game.partner):
        raise HTTPException(status_code=403, detail="Only the two players make moves")
    message = db.get(GroupMessage, game.message_id) if game.message_id else None
    gone = message is None or message.deleted_at is not None or message.removed_at is not None
    if game.status != GAME_ON or gone:
        raise HTTPException(status_code=403, detail="This game is over")
    return game


def move(me: User, chat: GroupChat, member: GroupMember, game_id: int, word: str | None, passing: bool, db: Session) -> GroupGame:  # fmt: skip
    need_tool(chat.id, "games", db)
    check_muted(member)
    game = _playing(me, chat, game_id, db)
    if game.turn != me.id:
        raise HTTPException(status_code=409, detail="It's the other player's turn")
    played: str | None = None
    if not passing:
        played = clean_word(word)
        if not one_letter_apart(current_word(game), played):
            raise HTTPException(status_code=400, detail="Change exactly one letter")
    game.moves = [*game.moves, {"by": int(me.id), "word": played, "at": now()}]
    game.turn = game.partner if me.id == game.started_by else game.started_by
    tell_chat(chat.id, db)  # the card changes in place; the chat's order doesn't
    db.commit()
    return game


def end(me: User, chat: GroupChat, game_id: int, db: Session) -> GroupGame:
    game = _game(chat, game_id, db, lock=True)
    if me.id not in (game.started_by, game.partner):
        raise HTTPException(status_code=403, detail="Only the two players can end it")
    if game.status == GAME_ON:
        game.status, game.turn, game.ended_by, game.ended_at = GAME_ENDED, None, me.id, now()
        tell_chat(chat.id, db)
        db.commit()
    return game


def waiting(me: User, chat: GroupChat, db: Session) -> dict[str, Any]:
    """Asks that involve me and haven't turned into games."""
    rows = (
        db.query(GroupGame)
        .filter(
            GroupGame.chat_id == chat.id,
            GroupGame.status.in_((GAME_ASKED, GAME_DECLINED)),
            (GroupGame.partner == me.id) | (GroupGame.started_by == me.id),
            GroupGame.created_at > now() - ASK_SECONDS,
        )
        .order_by(GroupGame.id)
        .all()
    )
    ids = {g.started_by for g in rows} | {g.partner for g in rows}
    names = {int(u.id): str(u.username) for u in db.query(User).filter(User.id.in_(ids))}
    asked_me = [
        {"id": g.id, "by": names.get(g.started_by), "word": g.opening, "created_at": g.created_at}
        for g in rows
        if g.partner == me.id and g.status == GAME_ASKED
    ]
    mine = [
        {
            "id": g.id,
            "partner": names.get(g.partner),
            "status": g.status,
            "created_at": g.created_at,
        }
        for g in rows
        if g.started_by == me.id
    ]
    return {"asked_me": asked_me, "mine": mine}
