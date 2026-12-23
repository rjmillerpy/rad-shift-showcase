"""The board (app/learning/boards.py): pins, strings, edits and their history."""

import pytest

from tests.groups.conftest import World
from tests.learning.test_group_month import _do


@pytest.fixture()
def world(client, create_user, auth_header, db_session):
    made = World(client, create_user, auth_header, db_session)
    made.person("ann", "ben", "cyd")
    return made


@pytest.fixture()
def board(world):
    chat = world.chat("ann", "ben")
    made = _do(world, "ann", "POST", f"/{chat}/boards", json={"question": "later library hours?"})
    return chat, made["id"]


def _pin(world, who, chat, board_id, expect=200, **body):
    return _do(world, who, "POST", f"/{chat}/boards/{board_id}/pins", expect, json=body)


def test_outsiders_get_nothing(world, board):
    chat, board_id = board
    _do(world, "cyd", "GET", f"/{chat}/boards", 404)
    _do(world, "cyd", "GET", f"/{chat}/boards/{board_id}", 404)
    other = world.chat("cyd")
    _do(world, "cyd", "GET", f"/{other}/boards/{board_id}", 404)  # not this chat's board


def test_pins_and_strings(world, board):
    chat, board_id = board
    claim = _pin(world, "ann", chat, board_id, kind="claim",
                 title="Keeping the library open later would bring in more people.")  # fmt: skip
    _pin(world, "ann", chat, board_id, 422, kind="claim", title="x", link_url="https://a.b")
    pilot = _pin(world, "ben", chat, board_id, kind="source", title="Evening hours pilot",
                 quote="The west branch saw more visits.", link_url="https://example.org/r",
                 link_label="branch report · page 4", x=0.2, y=0.7)  # fmt: skip
    assert pilot["by"] == "ben" and pilot["edited"] is False and pilot["x"] == 0.2

    tied = _do(world, "ben", "POST", f"/{chat}/boards/{board_id}/strings",
               json={"source_id": pilot["id"], "claim_id": claim["id"], "stance": "backs"})  # fmt: skip
    # Posting again changes its stance, still one string.
    again = _do(world, "ann", "POST", f"/{chat}/boards/{board_id}/strings",
                json={"source_id": pilot["id"], "claim_id": claim["id"], "stance": "cuts"})  # fmt: skip
    assert again["id"] == tied["id"] and again["stance"] == "cuts"
    # A claim can't be the source end, nor a source the claim end.
    _do(world, "ann", "POST", f"/{chat}/boards/{board_id}/strings", 422,
        json={"source_id": claim["id"], "claim_id": pilot["id"], "stance": "backs"})  # fmt: skip

    whole = _do(world, "ben", "GET", f"/{chat}/boards/{board_id}")
    assert whole["question"] == "later library hours?" and whole["created_by"] == "ann"
    assert [p["kind"] for p in whole["pins"]] == ["claim", "source"]
    assert [(s["stance"], s["by"]) for s in whole["strings"]] == [("cuts", "ben")]
    listed = _do(world, "ben", "GET", f"/{chat}/boards")["boards"]
    assert [(b["question"], b["pins"]) for b in listed] == [("later library hours?", 2)]


def test_edits_keep_history_and_removing_drops_strings(world, board):
    chat, board_id = board
    claim = _pin(world, "ann", chat, board_id, kind="claim", title="More people come")
    src = _pin(world, "ann", chat, board_id, kind="source", title="Counts", note="maybe")
    _do(world, "ann", "POST", f"/{chat}/boards/{board_id}/strings",
        json={"source_id": src["id"], "claim_id": claim["id"], "stance": "backs"})  # fmt: skip

    edited = _do(world, "ben", "PATCH", f"/{chat}/pins/{src['id']}",
                 json={"title": "East branch counts", "note": ""})  # fmt: skip
    assert edited["title"] == "East branch counts" and edited["note"] is None
    assert edited["edited"] is True and edited["by"] == "ann"  # still ann's pin
    # Moving a pin isn't an edit worth keeping.
    _do(world, "ben", "PATCH", f"/{chat}/pins/{src['id']}", json={"x": 0.5, "y": 0.5})
    history = _do(world, "ann", "GET", f"/{chat}/pins/{src['id']}/history")["edits"]
    assert len(history) == 1 and history[0]["by"] == "ben"
    assert history[0]["before"]["title"] == "Counts" and history[0]["before"]["note"] == "maybe"

    _do(world, "ben", "DELETE", f"/{chat}/pins/{src['id']}", 204)
    whole = _do(world, "ann", "GET", f"/{chat}/boards/{board_id}")
    assert [p["id"] for p in whole["pins"]] == [claim["id"]] and whole["strings"] == []
    _do(world, "ann", "PATCH", f"/{chat}/pins/{src['id']}", 404, json={"title": "back?"})


def test_untie_and_rename(world, board):
    chat, board_id = board
    claim = _pin(world, "ann", chat, board_id, kind="claim", title="c")
    src = _pin(world, "ann", chat, board_id, kind="source", title="s")
    s = _do(world, "ann", "POST", f"/{chat}/boards/{board_id}/strings",
            json={"source_id": src["id"], "claim_id": claim["id"], "stance": "backs"})  # fmt: skip
    _do(world, "ben", "DELETE", f"/{chat}/strings/{s['id']}", 204)
    _do(world, "ben", "DELETE", f"/{chat}/strings/{s['id']}", 404)
    renamed = _do(world, "ben", "PATCH", f"/{chat}/boards/{board_id}", json={"question": "  "},
                  expect=422)  # fmt: skip
    assert renamed is not None
    assert _do(world, "ben", "PATCH", f"/{chat}/boards/{board_id}",
               json={"question": "open later?"})["question"] == "open later?"  # fmt: skip


def test_a_gone_account_reads_someone(world, board, db_session):
    chat, board_id = board
    _pin(world, "ben", chat, board_id, kind="claim", title="theirs")
    from app.learning.group_models import Board

    db_session.get(Board, board_id).created_by = None
    db_session.commit()
    assert _do(world, "ann", "GET", f"/{chat}/boards/{board_id}")["created_by"] == "someone"
