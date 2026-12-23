"""This month and the board, under /learning/groups/{chat_id} (contract: Phase 4 slice 1 API).
Active members of the chat only: anyone else gets 404, as if it weren't there."""

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.auth.models import User
from app.common.db import get_db
from app.common.deps import verified_user

from . import boards, months
from .group_schema import (
    BitOut,
    BitRequest,
    BoardOut,
    BoardRequest,
    BoardsResponse,
    MonthResponse,
    PinHistoryResponse,
    PinOut,
    PinPatch,
    PinRequest,
    StartRequest,
    StringOut,
    StringRequest,
    SuggestionOut,
    SuggestionRequest,
)

groups_router = APIRouter(prefix="/groups/{chat_id}")
NO_CONTENT = 204
Me = Depends(verified_user)
Db = Depends(get_db)


# --- This month ---


@groups_router.get("/month")
def get_month(chat_id: int, me: User = Me, db: Session = Db) -> MonthResponse:
    return months.month_view(me, chat_id, db)


@groups_router.post("/month/suggestions")
def suggest(
    chat_id: int, body: SuggestionRequest, me: User = Me, db: Session = Db
) -> SuggestionOut:
    return months.suggest(me, chat_id, body, db)


@groups_router.post("/month/suggestions/{suggestion_id}/vote")
def vote(chat_id: int, suggestion_id: int, me: User = Me, db: Session = Db) -> SuggestionOut:
    return months.vote(me, chat_id, suggestion_id, True, db)


@groups_router.delete("/month/suggestions/{suggestion_id}/vote")
def unvote(chat_id: int, suggestion_id: int, me: User = Me, db: Session = Db) -> SuggestionOut:
    return months.vote(me, chat_id, suggestion_id, False, db)


@groups_router.delete("/month/suggestions/{suggestion_id}", status_code=NO_CONTENT)
def drop_suggestion(chat_id: int, suggestion_id: int, me: User = Me, db: Session = Db) -> Response:
    months.drop_suggestion(me, chat_id, suggestion_id, db)
    return Response(status_code=NO_CONTENT)


@groups_router.post("/month/start")
def start(chat_id: int, body: StartRequest, me: User = Me, db: Session = Db) -> MonthResponse:
    return months.start(me, chat_id, body.suggestion_id, db)


@groups_router.post("/month/bits")
def add_bit(chat_id: int, body: BitRequest, me: User = Me, db: Session = Db) -> BitOut:
    return months.add_bit(me, chat_id, body, db)


@groups_router.post("/month/join")
def join(chat_id: int, me: User = Me, db: Session = Db) -> MonthResponse:
    return months.set_joined(me, chat_id, True, db)


@groups_router.delete("/month/join")
def leave(chat_id: int, me: User = Me, db: Session = Db) -> MonthResponse:
    return months.set_joined(me, chat_id, False, db)


# --- The board ---


@groups_router.get("/boards")
def list_boards(chat_id: int, me: User = Me, db: Session = Db) -> BoardsResponse:
    return boards.list_boards(me, chat_id, db)


@groups_router.post("/boards")
def new_board(chat_id: int, body: BoardRequest, me: User = Me, db: Session = Db) -> BoardOut:
    return boards.new_board(me, chat_id, body, db)


@groups_router.get("/boards/{board_id}")
def get_board(chat_id: int, board_id: int, me: User = Me, db: Session = Db) -> BoardOut:
    return boards.get_board(me, chat_id, board_id, db)


@groups_router.patch("/boards/{board_id}")
def rename_board(
    chat_id: int, board_id: int, body: BoardRequest, me: User = Me, db: Session = Db
) -> BoardOut:
    return boards.rename_board(me, chat_id, board_id, body, db)


@groups_router.post("/boards/{board_id}/pins")
def add_pin(
    chat_id: int, board_id: int, body: PinRequest, me: User = Me, db: Session = Db
) -> PinOut:
    return boards.add_pin(me, chat_id, board_id, body, db)


@groups_router.patch("/pins/{pin_id}")
def edit_pin(chat_id: int, pin_id: int, body: PinPatch, me: User = Me, db: Session = Db) -> PinOut:
    return boards.edit_pin(me, chat_id, pin_id, body, db)


@groups_router.delete("/pins/{pin_id}", status_code=NO_CONTENT)
def remove_pin(chat_id: int, pin_id: int, me: User = Me, db: Session = Db) -> Response:
    boards.remove_pin(me, chat_id, pin_id, db)
    return Response(status_code=NO_CONTENT)


@groups_router.get("/pins/{pin_id}/history")
def pin_history(chat_id: int, pin_id: int, me: User = Me, db: Session = Db) -> PinHistoryResponse:
    return boards.pin_history(me, chat_id, pin_id, db)


@groups_router.post("/boards/{board_id}/strings")
def tie(
    chat_id: int, board_id: int, body: StringRequest, me: User = Me, db: Session = Db
) -> StringOut:
    return boards.tie(me, chat_id, board_id, body, db)


@groups_router.delete("/strings/{string_id}", status_code=NO_CONTENT)
def untie(chat_id: int, string_id: int, me: User = Me, db: Session = Db) -> Response:
    boards.untie(me, chat_id, string_id, db)
    return Response(status_code=NO_CONTENT)
