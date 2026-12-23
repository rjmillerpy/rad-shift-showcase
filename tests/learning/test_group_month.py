"""This month (app/learning/months.py): suggest, vote, roll over, bits, join."""

import pytest

from app.learning import together
from app.learning.constants import DAY
from tests.groups.conftest import World

DEC_10 = 1_765_324_800  # 2025-12-10 00:00 UTC, a Wednesday
JAN_2 = 1_767_312_000  # 2026-01-02 00:00 UTC


@pytest.fixture()
def world(client, create_user, auth_header, db_session):
    made = World(client, create_user, auth_header, db_session)
    made.person("ann", "ben", "cyd")
    return made


@pytest.fixture()
def clock(monkeypatch):
    at = {"now": DEC_10}
    monkeypatch.setattr(together, "now", lambda: at["now"])
    from app.learning import boards, months

    monkeypatch.setattr(months, "now", lambda: at["now"])
    monkeypatch.setattr(boards, "now", lambda: at["now"])
    return at


def _do(world, who, method, path, expect=200, **kw):
    resp = world.client.request(method, f"/learning/groups{path}", headers=world.heads[who], **kw)
    assert resp.status_code == expect, f"{resp.status_code}: {resp.text}"
    return resp.json() if resp.content else None


def test_week_of_is_the_monday():
    assert together.week_of(DEC_10) == DEC_10 - 2 * DAY
    assert together.week_of(DEC_10 - 2 * DAY) == DEC_10 - 2 * DAY
    assert together.month_key(JAN_2) == "2026-01"


def test_only_members_see_it(world, clock):
    chat = world.chat("ann", "ben")
    _do(world, "cyd", "GET", f"/{chat}/month", 404)
    assert _do(world, "ben", "GET", f"/{chat}/month") == {
        "current": None, "suggestions": [], "earlier": [],
    }  # fmt: skip


def test_suggest_vote_and_start(world, clock):
    chat = world.chat("ann", "ben", "cyd")
    trees = _do(world, "ann", "POST", f"/{chat}/month/suggestions",
                json={"title": "trees on our street", "blurb": "  "})  # fmt: skip
    assert trees == {"id": trees["id"], "title": "trees on our street", "blurb": None, "by": "ann",
                     "votes": 0, "voted": False, "mine": True}  # fmt: skip
    birds = _do(world, "ben", "POST", f"/{chat}/month/suggestions", json={"title": "birds"})
    _do(world, "cyd", "POST", f"/{chat}/month/suggestions/{birds['id']}/vote")
    seen = _do(world, "ann", "GET", f"/{chat}/month")["suggestions"]
    assert [(s["title"], s["votes"], s["mine"]) for s in seen] == [
        ("birds", 1, False), ("trees on our street", 0, True),
    ]  # fmt: skip
    # Voting twice is one vote; unvoting takes it back.
    _do(world, "cyd", "POST", f"/{chat}/month/suggestions/{birds['id']}/vote")
    assert (
        _do(world, "cyd", "DELETE", f"/{chat}/month/suggestions/{birds['id']}/vote")["votes"] == 0
    )

    month = _do(world, "ben", "POST", f"/{chat}/month/start", json={"suggestion_id": trees["id"]})
    assert month["current"]["title"] == "trees on our street"
    assert month["current"]["month"] == "2025-12"
    assert [s["title"] for s in month["suggestions"]] == ["birds"]
    _do(world, "ann", "POST", f"/{chat}/month/start", 409, json={"suggestion_id": birds["id"]})


def test_three_ideas_waiting_at_most(world, clock):
    chat = world.chat("ann")
    for n in range(3):
        _do(world, "ann", "POST", f"/{chat}/month/suggestions", json={"title": f"idea {n}"})
    _do(world, "ann", "POST", f"/{chat}/month/suggestions", 409, json={"title": "one more"})


def test_the_most_voted_takes_over_next_month(world, clock):
    chat = world.chat("ann", "ben", "cyd")
    first = _do(world, "ann", "POST", f"/{chat}/month/suggestions", json={"title": "maps"})
    _do(world, "ann", "POST", f"/{chat}/month/start", json={"suggestion_id": first["id"]})
    a = _do(world, "ann", "POST", f"/{chat}/month/suggestions", json={"title": "a"})
    b = _do(world, "ben", "POST", f"/{chat}/month/suggestions", json={"title": "b"})
    _do(world, "ann", "POST", f"/{chat}/month/suggestions", json={"title": "no votes"})
    for who in ("ben", "cyd"):
        _do(world, who, "POST", f"/{chat}/month/suggestions/{b['id']}/vote")
    _do(world, "ann", "POST", f"/{chat}/month/suggestions/{a['id']}/vote")

    clock["now"] = JAN_2
    month = _do(world, "cyd", "GET", f"/{chat}/month")
    assert month["current"]["title"] == "b" and month["current"]["month"] == "2026-01"
    assert month["earlier"] == [{"title": "maps", "month": "2025-12"}]
    assert [s["title"] for s in month["suggestions"]] == ["a", "no votes"]


def test_no_votes_no_month(world, clock):
    chat = world.chat("ann")
    _do(world, "ann", "POST", f"/{chat}/month/suggestions", json={"title": "quiet"})
    clock["now"] = JAN_2
    assert _do(world, "ann", "GET", f"/{chat}/month")["current"] is None


def test_bits_by_week_and_joining_is_private(world, clock):
    chat = world.chat("ann", "ben")
    _do(world, "ann", "POST", f"/{chat}/month/bits", 409, json={"prompt": "too soon"})
    s = _do(world, "ann", "POST", f"/{chat}/month/suggestions", json={"title": "leaves"})
    _do(world, "ann", "POST", f"/{chat}/month/start", json={"suggestion_id": s["id"]})
    _do(world, "ben", "POST", f"/{chat}/month/bits", json={"prompt": "find a maple"})
    clock["now"] = DEC_10 + 7 * DAY
    _do(world, "ann", "POST", f"/{chat}/month/bits", 422,
        json={"prompt": "x", "link_url": "javascript:alert(1)"})  # fmt: skip
    _do(world, "ann", "POST", f"/{chat}/month/bits",
        json={"prompt": "look at the leaves", "link_url": "https://example.org/leaves",
              "link_label": "leaf guide"})  # fmt: skip

    joined = _do(world, "ben", "POST", f"/{chat}/month/join")["current"]
    assert joined["joined"] is True
    assert joined["this_week"]["prompt"] == "look at the leaves"
    assert [b["prompt"] for b in joined["earlier_bits"]] == ["find a maple"]
    # Nobody else sees who joined.
    assert _do(world, "ann", "GET", f"/{chat}/month")["current"]["joined"] is False
    assert _do(world, "ben", "DELETE", f"/{chat}/month/join")["current"]["joined"] is False


def test_who_can_drop_a_suggestion(world, clock):
    chat = world.chat("ann", "ben", "cyd")
    s = _do(world, "ben", "POST", f"/{chat}/month/suggestions", json={"title": "mine"})
    _do(world, "cyd", "DELETE", f"/{chat}/month/suggestions/{s['id']}", 403)
    _do(world, "ann", "DELETE", f"/{chat}/month/suggestions/{s['id']}", 204)  # the owner
    _do(world, "ben", "POST", f"/{chat}/month/suggestions/{s['id']}/vote", 404)


def test_a_vote_mid_month_doesnt_start_anything(world, clock):
    chat = world.chat("ann", "ben")
    s = _do(world, "ann", "POST", f"/{chat}/month/suggestions", json={"title": "soon"})
    _do(world, "ben", "POST", f"/{chat}/month/suggestions/{s['id']}/vote")
    assert _do(world, "ann", "GET", f"/{chat}/month")["current"] is None
    clock["now"] = JAN_2
    assert _do(world, "ann", "GET", f"/{chat}/month")["current"]["title"] == "soon"
