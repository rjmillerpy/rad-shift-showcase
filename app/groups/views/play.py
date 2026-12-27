"""Chat widgets, one letter over and the catch-up digest (slice 3)."""

from fastapi import APIRouter, Depends

from app.common.schema import StatusResponse

from .. import catch_up, games, widgets
from ..game_out import one_game_out
from ..schema import (
    AcceptedResponse,
    AskedResponse,
    CatchUpResponse,
    GameIn,
    GameOut,
    GamesResponse,
    MoveIn,
    WidgetEditIn,
    WidgetIn,
    WidgetOut,
    WidgetRenameIn,
    WidgetsResponse,
)
from ._deps import Seat, seat, verified_seat

router = APIRouter()


# ── Widgets ──────────────────────────────────────────────────────────


@router.get("/{chat_id}/widgets")
def list_widgets(archived: bool = False, at: Seat = Depends(seat)) -> WidgetsResponse:
    return WidgetsResponse.model_validate(widgets.list_widgets(at.chat, at.member, archived, at.db))


@router.post("/{chat_id}/widgets")
def add_widget(body: WidgetIn, at: Seat = Depends(verified_seat)) -> WidgetOut:
    made = widgets.add_widget(at.me, at.chat, at.member, body.kind, body.name, at.db)
    return WidgetOut.model_validate(widgets.one_out(made, at.db))


@router.patch("/{chat_id}/widgets/{widget_id}")
def rename_widget(widget_id: int, body: WidgetRenameIn, at: Seat = Depends(verified_seat)) -> WidgetOut:  # fmt: skip
    changed = widgets.rename_widget(at.chat, at.member, widget_id, body.name, at.db)
    return WidgetOut.model_validate(widgets.one_out(changed, at.db))


@router.delete("/{chat_id}/widgets/{widget_id}")
def remove_widget(widget_id: int, at: Seat = Depends(verified_seat)) -> StatusResponse:
    widgets.archive_widget(at.me, at.chat, at.member, widget_id, True, at.db)
    return StatusResponse(status="archived")


@router.post("/{chat_id}/widgets/{widget_id}/restore")
def restore_widget(widget_id: int, at: Seat = Depends(verified_seat)) -> WidgetOut:
    back = widgets.archive_widget(at.me, at.chat, at.member, widget_id, False, at.db)
    return WidgetOut.model_validate(widgets.one_out(back, at.db))


@router.post("/{chat_id}/widgets/{widget_id}/edit")
def edit_widget(widget_id: int, body: WidgetEditIn, at: Seat = Depends(verified_seat)) -> WidgetOut:  # fmt: skip
    op = body.model_dump()
    changed = widgets.edit_widget(at.me, at.chat, at.member, widget_id, op, at.db)
    return WidgetOut.model_validate(widgets.one_out(changed, at.db))


# ── One letter over ──────────────────────────────────────────────────


@router.get("/{chat_id}/games")
def waiting_games(at: Seat = Depends(seat)) -> GamesResponse:
    return GamesResponse.model_validate(games.waiting(at.me, at.chat, at.db))


@router.post("/{chat_id}/games")
def ask_game(body: GameIn, at: Seat = Depends(verified_seat)) -> AskedResponse:
    game = games.ask(at.me, at.chat, at.member, body.partner, body.word, at.db)
    return AskedResponse(id=game.id, status=game.status)


@router.post("/{chat_id}/games/{game_id}/accept")
def accept_game(game_id: int, at: Seat = Depends(verified_seat)) -> AcceptedResponse:
    message = games.accept(at.me, at.chat, at.member, game_id, at.db)
    return AcceptedResponse(message_id=message.id)


@router.post("/{chat_id}/games/{game_id}/decline")
def decline_game(game_id: int, at: Seat = Depends(verified_seat)) -> StatusResponse:
    games.decline(at.me, at.chat, game_id, at.db)
    return StatusResponse(status="declined")


@router.post("/{chat_id}/games/{game_id}/move")
def move(game_id: int, body: MoveIn, at: Seat = Depends(verified_seat)) -> GameOut:
    game = games.move(at.me, at.chat, at.member, game_id, body.word, body.passing, at.db)
    return GameOut.model_validate(one_game_out(game, int(at.me.id), at.db))


@router.post("/{chat_id}/games/{game_id}/end")
def end_game(game_id: int, at: Seat = Depends(verified_seat)) -> GameOut:
    game = games.end(at.me, at.chat, game_id, at.db)
    return GameOut.model_validate(one_game_out(game, int(at.me.id), at.db))


# ── Catch-up ─────────────────────────────────────────────────────────


@router.get("/{chat_id}/catch-up")
def catch_up_digest(at: Seat = Depends(seat)) -> CatchUpResponse:
    return CatchUpResponse.model_validate(catch_up.catch_up(at.me, at.chat, at.member, at.db))
