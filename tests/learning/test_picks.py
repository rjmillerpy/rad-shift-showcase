"""Might be your thing (app/learning/picks.py): a puzzle and a story a day."""

import datetime as dt
from collections import Counter

import pytest

from app.learning import picks
from app.learning.picks_data import BY_KIND, CATALOGUE, PUZZLES, STORIES, TAG_PHRASES

DEC_23 = 1_797_984_000  # 2026-12-23 00:00 UTC
TODAY = "2026-12-23"
BANNED = ("skill", "level", "score", "brain", "training", "streak", "correct")


@pytest.fixture()
def clock(monkeypatch):
    at = {"now": DEC_23 + 3600}
    monkeypatch.setattr(picks, "now", lambda: at["now"])
    return at


@pytest.fixture()
def people(client, create_user, auth_header):
    for name in ("ann", "ben"):
        create_user(username=name)
    return {name: auth_header(name) for name in ("ann", "ben")}


def _get(client, head, path, expect=200, **params):
    resp = client.get(f"/learning{path}", headers=head, params=params)
    assert resp.status_code == expect, resp.text
    return resp.json()


def test_the_catalogue_is_whole():
    assert len(CATALOGUE) == len(PUZZLES) + len(STORIES)
    for item in PUZZLES:
        assert item.kind == "puzzle" and item.hint and item.answer
    for item in STORIES:
        assert item.kind == "story" and item.hint is None and item.answer is None
    for item in CATALOGUE.values():
        assert item.tags and all(tag in TAG_PHRASES for tag in item.tags), item.id
        words = f"{item.title} {item.teaser} {item.body} {item.hint} {item.answer}".lower()
        assert not any(word in words for word in BANNED), item.id
    assert not any(word in phrase for phrase in TAG_PHRASES.values() for word in BANNED)


def test_signed_out_gets_nothing(client):
    assert client.get("/learning/picks", params={"day": TODAY}).status_code == 401


def test_a_puzzle_and_a_story_that_hold_all_day(client, people, clock):
    first = _get(client, people["ann"], "/picks", day=TODAY)
    assert first["puzzle"]["kind"] == "puzzle" and first["story"]["kind"] == "story"
    assert first["personal"] is True and first["puzzle"]["why"] is None
    clock["now"] += 6 * 3600
    assert _get(client, people["ann"], "/picks", day=TODAY) == first


def test_the_day_is_the_readers_own_within_a_day_of_utc(client, people, clock):
    _get(client, people["ann"], "/picks", day="2026-12-22")
    _get(client, people["ann"], "/picks", day="2026-12-24")
    _get(client, people["ann"], "/picks", 422, day="2026-12-26")
    _get(client, people["ann"], "/picks", 422, day="2026-13-01")
    _get(client, people["ann"], "/picks", 422, day="soon")


def test_something_else_walks_a_fixed_order_and_stops_at_five(client, people, clock):
    seen = [_get(client, people["ann"], "/picks", day=TODAY, skip=n) for n in range(6)]
    puzzles = [s["puzzle"]["id"] for s in seen]
    assert len(set(puzzles)) == 6
    assert _get(client, people["ann"], "/picks", day=TODAY, skip=2) == seen[2]
    _get(client, people["ann"], "/picks", 422, day=TODAY, skip=6)


def test_past_picks_keep_the_pair_first_shown(client, people, clock):
    shown = _get(client, people["ann"], "/picks", day=TODAY)
    _get(client, people["ann"], "/picks", day=TODAY, skip=3)
    clock["now"] += 86_400
    _get(client, people["ann"], "/picks", day="2026-12-24")
    past = _get(client, people["ann"], "/picks/past")["picks"]
    assert [p["day"] for p in past] == ["2026-12-24", TODAY]
    assert past[1]["puzzle"]["id"] == shown["puzzle"]["id"]
    assert past[1]["story"]["id"] == shown["story"]["id"]
    assert _get(client, people["ben"], "/picks/past") == {"picks": []}


def test_liking_is_remembered_and_explains_later_picks(client, people, clock):
    liked = client.post("/learning/picks/p-spare-key/like", headers=people["ann"])
    assert liked.status_code == 200 and liked.json()["liked"] is True
    again = client.post("/learning/picks/p-spare-key/like", headers=people["ann"])
    assert again.json()["liked"] is True
    found = None
    for skip in range(6):
        pick = _get(client, people["ann"], "/picks", day=TODAY, skip=skip)
        for item in (pick["puzzle"], pick["story"]):
            if item["why"]:
                found = item
    assert found is not None
    assert found["why"] in {f"you liked {TAG_PHRASES[t]}." for t in ("locks", "mystery")}
    gone = client.delete("/learning/picks/p-spare-key/like", headers=people["ann"])
    assert gone.json()["liked"] is False


def test_unknown_picks_are_404(client, people, clock):
    assert client.post("/learning/picks/p-nope/like", headers=people["ann"]).status_code == 404
    assert client.post("/learning/picks/BAD_ID!/like", headers=people["ann"]).status_code == 422


def test_likes_lean_the_days_toward_that_taste():
    """Over two months, liked tags turn up more often than they would by chance."""
    tags = Counter({"growing": 1, "night": 1})
    days = [(dt.date(2027, 1, 1) + dt.timedelta(days=n)).isoformat() for n in range(60)]
    plain = sum(_has(picks._choose("story", "7", d, Counter(), 0), tags) for d in days)
    leaned = sum(_has(picks._choose("story", "7", d, tags, 0), tags) for d in days)
    assert leaned > plain


def _has(item, tags):
    return any(tags[t] for t in item.tags)


def test_not_personal_means_everyone_gets_the_same(client, people, clock):
    client.post("/learning/picks/s-cat-mayor/like", headers=people["ann"])
    for who in ("ann", "ben"):
        put = client.put("/learning/picks/settings", headers=people[who], json={"personal": False})
        assert put.json() == {"personal": False}
    ann = _get(client, people["ann"], "/picks", day=TODAY)
    ben = _get(client, people["ben"], "/picks", day=TODAY)
    assert ann["personal"] is False and ann["story"]["why"] is None
    assert ann["puzzle"]["id"] == ben["puzzle"]["id"] and ann["story"]["id"] == ben["story"]["id"]
    assert _get(client, people["ann"], "/picks/settings") == {"personal": False}


def test_start_fresh_forgets_every_like(client, people, clock):
    for item in BY_KIND["story"][:3]:
        client.post(f"/learning/picks/{item.id}/like", headers=people["ann"])
    assert client.delete("/learning/picks/likes", headers=people["ann"]).status_code == 204
    for skip in range(6):
        pick = _get(client, people["ann"], "/picks", day=TODAY, skip=skip)
        assert pick["puzzle"]["why"] is None and pick["story"]["why"] is None
        assert not pick["story"]["liked"]
