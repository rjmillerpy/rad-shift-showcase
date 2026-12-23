"""The board: a group's shared research. Each board asks one question; members
pin claims and sources and tie them with strings ("backs it" / "cuts against
it"). Everyone in the group can pin, connect and edit; a pin keeps who pinned
it and what it said before each edit. Links are shown, never fetched."""

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.auth.models import User

from .constants import PinKind
from .group_models import Board, BoardPin, BoardString, PinEdit
from .group_schema import (
    BoardOut,
    BoardRequest,
    BoardsResponse,
    BoardSummary,
    PinEditOut,
    PinHistoryResponse,
    PinOut,
    PinPatch,
    PinRequest,
    StringOut,
    StringRequest,
)
from .together import membership, missing, name_of, names, now

# What an edit can change, and what history keeps of it.
PIN_TEXT = ("title", "quote", "link_url", "link_label", "note")


def list_boards(me: User, chat_id: int, db: Session) -> BoardsResponse:
    membership(me, chat_id, db)
    live = func.count(BoardPin.id)
    rows = (
        db.query(Board, live)
        .outerjoin(BoardPin, (BoardPin.board_id == Board.id) & BoardPin.removed_at.is_(None))
        .filter(Board.chat_id == chat_id)
        .group_by(Board.id)
        .order_by(Board.updated_at.desc(), Board.id.desc())
        .all()
    )
    return BoardsResponse(
        boards=[
            BoardSummary(id=int(b.id), question=b.question, pins=n, updated_at=b.updated_at)
            for b, n in rows
        ]
    )


def new_board(me: User, chat_id: int, body: BoardRequest, db: Session) -> BoardOut:
    membership(me, chat_id, db)
    at = now()
    board = Board(
        chat_id=chat_id, question=body.question, created_by=int(me.id), created_at=at, updated_at=at
    )
    db.add(board)
    db.commit()
    return board_out(board, db)


def get_board(me: User, chat_id: int, board_id: int, db: Session) -> BoardOut:
    membership(me, chat_id, db)
    return board_out(_board(chat_id, board_id, db), db)


def rename_board(
    me: User, chat_id: int, board_id: int, body: BoardRequest, db: Session
) -> BoardOut:
    membership(me, chat_id, db)
    board = _board(chat_id, board_id, db)
    board.question = body.question
    board.updated_at = now()
    db.commit()
    return board_out(board, db)


def add_pin(me: User, chat_id: int, board_id: int, body: PinRequest, db: Session) -> PinOut:
    membership(me, chat_id, db)
    board = _board(chat_id, board_id, db)
    if body.kind == PinKind.CLAIM and body.link_url:
        raise HTTPException(status_code=422, detail="a claim has no link: pin the source")
    at = now()
    pin = BoardPin(
        board_id=board.id,
        kind=body.kind.value,
        title=body.title,
        quote=body.quote,
        link_url=body.link_url,
        link_label=body.link_label,
        note=body.note,
        x=body.x,
        y=body.y,
        pinned_by=int(me.id),
        created_at=at,
    )
    board.updated_at = at
    db.add(pin)
    db.commit()
    return _pin_out(pin, names([pin.pinned_by], db))


def edit_pin(me: User, chat_id: int, pin_id: int, body: PinPatch, db: Session) -> PinOut:
    membership(me, chat_id, db)
    pin, board = _pin(chat_id, pin_id, db)
    sent = body.model_dump(exclude_unset=True)
    changes = {k: v for k, v in sent.items() if getattr(pin, k) != v}
    if "title" in changes and changes["title"] is None:
        changes.pop("title")  # a pin always has a title
    if pin.kind == PinKind.CLAIM and changes.get("link_url"):
        raise HTTPException(status_code=422, detail="a claim has no link: pin the source")
    text_changes = [k for k in changes if k in PIN_TEXT]
    at = now()
    if text_changes:
        db.add(
            PinEdit(
                pin_id=pin.id,
                edited_by=int(me.id),
                at=at,
                before={k: getattr(pin, k) for k in PIN_TEXT},
            )
        )
        pin.edited_at = at
    for key, value in changes.items():
        setattr(pin, key, value)
    if changes:
        board.updated_at = at
    db.commit()
    return _pin_out(pin, names([pin.pinned_by], db))


def remove_pin(me: User, chat_id: int, pin_id: int, db: Session) -> None:
    membership(me, chat_id, db)
    pin, board = _pin(chat_id, pin_id, db)
    at = now()
    pin.removed_at = at
    board.updated_at = at
    db.query(BoardString).filter(
        (BoardString.source_id == pin.id) | (BoardString.claim_id == pin.id)
    ).delete(synchronize_session=False)
    db.commit()


def pin_history(me: User, chat_id: int, pin_id: int, db: Session) -> PinHistoryResponse:
    membership(me, chat_id, db)
    pin = db.get(BoardPin, pin_id)
    if pin is None or _board_or_none(chat_id, pin.board_id, db) is None:
        raise missing("pin")
    edits = (
        db.query(PinEdit)
        .filter(PinEdit.pin_id == pin.id)
        .order_by(PinEdit.at.desc(), PinEdit.id.desc())
        .all()
    )
    found = names((e.edited_by for e in edits), db)
    return PinHistoryResponse(
        edits=[PinEditOut(by=name_of(found, e.edited_by), at=e.at, before=e.before) for e in edits]
    )


def tie(me: User, chat_id: int, board_id: int, body: StringRequest, db: Session) -> StringOut:
    membership(me, chat_id, db)
    board = _board(chat_id, board_id, db)
    source = _live_pin_on(board, body.source_id, PinKind.SOURCE, db)
    claim = _live_pin_on(board, body.claim_id, PinKind.CLAIM, db)
    at = now()
    row = (
        db.query(BoardString)
        .filter(BoardString.source_id == source.id, BoardString.claim_id == claim.id)
        .first()
    )
    if row is None:
        row = BoardString(
            board_id=board.id,
            source_id=source.id,
            claim_id=claim.id,
            stance=body.stance.value,
            note=body.note,
            added_by=int(me.id),
            created_at=at,
        )
        db.add(row)
    else:  # posting again changes its stance
        row.stance = body.stance.value
        row.note = body.note
    board.updated_at = at
    db.commit()
    return _string_out(row, names([row.added_by], db))


def untie(me: User, chat_id: int, string_id: int, db: Session) -> None:
    membership(me, chat_id, db)
    row = db.get(BoardString, string_id)
    board = _board_or_none(chat_id, row.board_id, db) if row else None
    if row is None or board is None:
        raise missing("string")
    db.delete(row)
    board.updated_at = now()
    db.commit()


# --- helpers ---


def board_out(board: Board, db: Session) -> BoardOut:
    pins = (
        db.query(BoardPin)
        .filter(BoardPin.board_id == board.id, BoardPin.removed_at.is_(None))
        .order_by(BoardPin.created_at, BoardPin.id)
        .all()
    )
    strings = (
        db.query(BoardString)
        .filter(BoardString.board_id == board.id)
        .order_by(BoardString.id)
        .all()
    )
    found = names(
        [board.created_by, *(p.pinned_by for p in pins), *(s.added_by for s in strings)], db
    )
    return BoardOut(
        id=int(board.id),
        question=board.question,
        created_by=name_of(found, board.created_by),
        created_at=board.created_at,
        updated_at=board.updated_at,
        pins=[_pin_out(p, found) for p in pins],
        strings=[_string_out(s, found) for s in strings],
    )


def _board_or_none(chat_id: int, board_id: int, db: Session) -> Board | None:
    board = db.get(Board, board_id)
    return board if board is not None and board.chat_id == chat_id else None


def _board(chat_id: int, board_id: int, db: Session) -> Board:
    board = _board_or_none(chat_id, board_id, db)
    if board is None:
        raise missing("board")
    return board


def _pin(chat_id: int, pin_id: int, db: Session) -> tuple[BoardPin, Board]:
    pin = db.get(BoardPin, pin_id)
    board = _board_or_none(chat_id, pin.board_id, db) if pin else None
    if pin is None or board is None or pin.removed_at is not None:
        raise missing("pin")
    return pin, board


def _live_pin_on(board: Board, pin_id: int, kind: PinKind, db: Session) -> BoardPin:
    pin = db.get(BoardPin, pin_id)
    if pin is None or pin.board_id != board.id or pin.removed_at is not None or pin.kind != kind:
        raise HTTPException(status_code=422, detail=f"that's not a {kind.value} on this board")
    return pin


def _pin_out(pin: BoardPin, found: dict[int | None, str]) -> PinOut:
    return PinOut(
        id=int(pin.id),
        kind=pin.kind,
        title=pin.title,
        quote=pin.quote,
        link_url=pin.link_url,
        link_label=pin.link_label,
        note=pin.note,
        by=name_of(found, pin.pinned_by),
        at=pin.created_at,
        edited=pin.edited_at is not None,
        x=pin.x,
        y=pin.y,
    )


def _string_out(row: BoardString, found: dict[int | None, str]) -> StringOut:
    return StringOut(
        id=int(row.id),
        source_id=row.source_id,
        claim_id=row.claim_id,
        stance=row.stance,
        note=row.note,
        by=name_of(found, row.added_by),
    )
