"""What a game shows each reader (kept apart so the message list can use it)."""

from typing import Any

from sqlalchemy.orm import Session

from app.auth.models import User

from .constants import KIND_GAME
from .models import GroupGame, GroupMessage


def current_word(game: GroupGame) -> str:
    words = [m["word"] for m in game.moves if m["word"] is not None]
    return words[-1] if words else game.opening


def game_out(game: GroupGame, names: dict[int, str], me_id: int) -> dict[str, Any]:
    return {
        "id": game.id,
        "players": [names.get(game.started_by), names.get(game.partner)],
        "status": game.status,
        "word": current_word(game),
        "moves": [{"by": names.get(m["by"]), "word": m["word"], "at": m["at"]} for m in game.moves],
        "turn": names.get(game.turn) if game.turn is not None else None,
        "my_turn": game.turn == me_id,
        "ended_by": names.get(game.ended_by) if game.ended_by is not None else None,
    }


def one_game_out(game: GroupGame, me_id: int, db: Session) -> dict[str, Any]:
    ids = {game.started_by, game.partner}
    names = {int(u.id): str(u.username) for u in db.query(User).filter(User.id.in_(ids))}
    return game_out(game, names, me_id)


def games_for(me_id: int, rows: list[GroupMessage], db: Session) -> dict[int, dict[str, Any]]:
    """Game details for the game cards on a page of messages, keyed by message id."""
    ids = [m.id for m in rows if m.kind == KIND_GAME]
    if not ids:
        return {}
    games = db.query(GroupGame).filter(GroupGame.message_id.in_(ids)).all()
    people = {g.started_by for g in games} | {g.partner for g in games}
    names = {int(u.id): str(u.username) for u in db.query(User).filter(User.id.in_(people))}
    return {int(g.message_id or 0): game_out(g, names, me_id) for g in games}
