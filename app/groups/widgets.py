"""Chat widgets (slice 3): a shared list, a tally and a short note.

Each widget is one copy that belongs to the chat, not to whoever added it.
Every member who can post edits its contents; the owner and admins (or
everyone, when the chat opens that up) add, rename, remove and restore them.
Removing archives the widget with its contents. Edits never post into the
conversation: the widget shows who changed it last and when.

Changes to different items never clash. A change to an item (or the note)
that someone else changed first is refused with the newer copy, so the person
sees it before overwriting it.
"""

from copy import deepcopy
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.auth.models import User

from .access import now, tell_chat
from .announce import need_poster
from .constants import (
    CHANGED_FIRST,
    MAX_COUNT,
    MAX_COUNTER_LABEL,
    MAX_COUNTERS,
    MAX_ITEM_TEXT,
    MAX_LIST_ITEMS,
    MAX_NOTE,
    MAX_WIDGET_NAME,
    MAX_WIDGETS,
    RANK,
    ROLE_ADMIN,
    WIDGET_KINDS,
    WIDGET_NOT_FOUND,
)
from .messages import check_muted
from .models import GroupChat, GroupMember, GroupWidget
from .tools import need_tool, tools_of

MANAGERS_ONLY = "Only the owner and admins can do that with widgets here"
EMPTY = {"list": {"items": []}, "tally": {"counters": []}, "note": {"text": ""}}


def can_manage(chat: GroupChat, member: GroupMember, db: Session) -> bool:
    return RANK[member.role] >= RANK[ROLE_ADMIN] or bool(tools_of(chat.id, db).widgets_open)


def _need_manager(chat: GroupChat, member: GroupMember, db: Session) -> None:
    if not can_manage(chat, member, db):
        raise HTTPException(status_code=403, detail=MANAGERS_ONLY)


def _words(text: str | None, most: int, what: str, allow_empty: bool = False) -> str:
    cleaned = " ".join((text or "").split())
    if (not cleaned and not allow_empty) or len(cleaned) > most:
        raise HTTPException(status_code=400, detail=f"Give the {what} 1 to {most} characters")
    return cleaned


def _widget(chat: GroupChat, widget_id: int, db: Session, lock: bool = False) -> GroupWidget:
    query = db.query(GroupWidget).filter_by(id=widget_id, chat_id=chat.id)
    found = (query.with_for_update() if lock else query).first()
    if found is None:
        raise HTTPException(status_code=404, detail=WIDGET_NOT_FOUND)
    return found


def widget_out(widget: GroupWidget, names: dict[int, str]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": widget.id, "kind": widget.kind, "name": widget.name, "version": widget.version,
        "updated_by": names.get(widget.updated_by or 0), "updated_at": widget.updated_at,
        "archived_at": widget.archived_at,
    }  # fmt: skip
    out[widget.kind] = deepcopy(widget.data)
    return out


def _names(widgets: list[GroupWidget], db: Session) -> dict[int, str]:
    ids = {w.updated_by for w in widgets if w.updated_by is not None}
    if not ids:
        return {}
    return {int(u.id): str(u.username) for u in db.query(User).filter(User.id.in_(ids))}


def one_out(widget: GroupWidget, db: Session) -> dict[str, Any]:
    return widget_out(widget, _names([widget], db))


def list_widgets(chat: GroupChat, member: GroupMember, archived: bool, db: Session) -> dict[str, Any]:  # fmt: skip
    need_tool(chat.id, "widgets", db)
    manager = can_manage(chat, member, db)
    if archived and not manager:
        raise HTTPException(status_code=403, detail=MANAGERS_ONLY)
    query = db.query(GroupWidget).filter_by(chat_id=chat.id)
    query = query.filter(
        GroupWidget.archived_at.is_not(None) if archived else GroupWidget.archived_at.is_(None)
    )
    rows = query.order_by(GroupWidget.id).all()
    names = _names(rows, db)
    return {"widgets": [widget_out(w, names) for w in rows], "can_manage": manager}


def add_widget(me: User, chat: GroupChat, member: GroupMember, kind: str, name: str, db: Session) -> GroupWidget:  # fmt: skip
    need_tool(chat.id, "widgets", db)
    _need_manager(chat, member, db)
    if kind not in WIDGET_KINDS:
        raise HTTPException(status_code=400, detail="A list, a tally or a note")
    name = _words(name, MAX_WIDGET_NAME, "name")
    live = db.query(GroupWidget.id).filter_by(chat_id=chat.id, archived_at=None).count()
    if live >= MAX_WIDGETS:
        raise HTTPException(status_code=400, detail=f"Up to {MAX_WIDGETS} widgets in a chat")
    at = now()
    widget = GroupWidget(
        chat_id=chat.id, kind=kind, name=name, data=deepcopy(EMPTY[kind]), version=1, next_id=1,
        created_by=me.id, created_at=at, updated_by=me.id, updated_at=at,
    )  # fmt: skip
    db.add(widget)
    db.flush()
    tell_chat(chat.id, db)
    db.commit()
    return widget


def rename_widget(chat: GroupChat, member: GroupMember, widget_id: int, name: str, db: Session) -> GroupWidget:  # fmt: skip
    need_tool(chat.id, "widgets", db)
    _need_manager(chat, member, db)
    widget = _widget(chat, widget_id, db, lock=True)
    widget.name = _words(name, MAX_WIDGET_NAME, "name")
    tell_chat(chat.id, db)
    db.commit()
    return widget


def archive_widget(me: User, chat: GroupChat, member: GroupMember, widget_id: int, archive: bool, db: Session) -> GroupWidget:  # fmt: skip
    """Remove (archive, contents kept) or restore."""
    need_tool(chat.id, "widgets", db)
    _need_manager(chat, member, db)
    widget = _widget(chat, widget_id, db, lock=True)
    if archive and widget.archived_at is None:
        widget.archived_at, widget.archived_by = now(), me.id
    elif not archive and widget.archived_at is not None:
        live = db.query(GroupWidget.id).filter_by(chat_id=chat.id, archived_at=None).count()
        if live >= MAX_WIDGETS:
            raise HTTPException(status_code=400, detail=f"Up to {MAX_WIDGETS} widgets in a chat")
        widget.archived_at = widget.archived_by = None
    tell_chat(chat.id, db)
    db.commit()
    return widget


# ── Editing the contents ─────────────────────────────────────────────


def _clash(widget: GroupWidget, db: Session) -> HTTPException:
    return HTTPException(
        status_code=409, detail={"message": CHANGED_FIRST, "widget": one_out(widget, db)}
    )


def _fresh_id(widget: GroupWidget) -> str:
    made = widget.next_id
    widget.next_id = made + 1
    return str(made)


def _find(rows: list[dict], key: str | None, what: str) -> dict:
    found = next((r for r in rows if r["id"] == key), None)
    if found is None:
        raise HTTPException(status_code=404, detail=f"That {what} is gone")
    return found


def _edit_list(widget: GroupWidget, data: dict, op: dict, db: Session) -> None:
    items: list[dict] = data["items"]
    if op["op"] == "add_item":
        if len(items) >= MAX_LIST_ITEMS:
            raise HTTPException(status_code=400, detail=f"Up to {MAX_LIST_ITEMS} things on a list")
        text = _words(op.get("text"), MAX_ITEM_TEXT, "item")
        items.append({"id": _fresh_id(widget), "text": text, "done": False, "rev": 1})
    elif op["op"] == "set_item":
        item = _find(items, op.get("item_id"), "item")
        if op.get("rev") != item["rev"]:
            raise _clash(widget, db)
        if op.get("text") is not None:
            item["text"] = _words(op["text"], MAX_ITEM_TEXT, "item")
        if op.get("done") is not None:
            item["done"] = bool(op["done"])
        item["rev"] += 1
    elif op["op"] == "remove_item":
        items.remove(_find(items, op.get("item_id"), "item"))
    else:
        raise HTTPException(status_code=400, detail="That isn't something a list does")


def _edit_tally(widget: GroupWidget, data: dict, op: dict) -> None:
    counters: list[dict] = data["counters"]
    if op["op"] == "add_counter":
        if len(counters) >= MAX_COUNTERS:
            raise HTTPException(status_code=400, detail=f"Up to {MAX_COUNTERS} counters")
        label = _words(op.get("label"), MAX_COUNTER_LABEL, "label")
        counters.append({"id": _fresh_id(widget), "label": label, "count": 0})
    elif op["op"] == "bump":
        counter = _find(counters, op.get("counter_id"), "counter")
        if op.get("by") not in (1, -1):
            raise HTTPException(status_code=400, detail="Up or down by one")
        counter["count"] = min(MAX_COUNT, max(0, counter["count"] + op["by"]))
    elif op["op"] == "remove_counter":
        counters.remove(_find(counters, op.get("counter_id"), "counter"))
    else:
        raise HTTPException(status_code=400, detail="That isn't something a tally does")


def _edit_note(widget: GroupWidget, data: dict, op: dict, db: Session) -> None:
    if op["op"] != "set_text":
        raise HTTPException(status_code=400, detail="That isn't something a note does")
    if op.get("version") != widget.version:
        raise _clash(widget, db)
    text = (op.get("text") or "").strip()
    if len(text) > MAX_NOTE:
        raise HTTPException(status_code=400, detail=f"Up to {MAX_NOTE} characters in a note")
    data["text"] = text


def edit_widget(me: User, chat: GroupChat, member: GroupMember, widget_id: int, op: dict, db: Session) -> GroupWidget:  # fmt: skip
    need_tool(chat.id, "widgets", db)
    check_muted(member)
    need_poster(chat, me, db)
    widget = _widget(chat, widget_id, db, lock=True)
    if widget.archived_at is not None:
        raise HTTPException(status_code=403, detail="This widget was removed")
    data = deepcopy(widget.data)  # a new object, so the JSON column notices the change
    if widget.kind == "list":
        _edit_list(widget, data, op, db)
    elif widget.kind == "tally":
        _edit_tally(widget, data, op)
    else:
        _edit_note(widget, data, op, db)
    widget.data, widget.version = data, widget.version + 1
    widget.updated_by, widget.updated_at = me.id, now()
    tell_chat(chat.id, db)
    db.commit()
    return widget
