"""Polls and events: secret, quiet, and powerless over anyone."""

import time

import pytest

from app.groups.models import GroupEvent, GroupPoll
from app.notifications.models import Notification

ON = {"channels": True, "threads": True, "polls_events": True, "pins": True}
HOUR = 3_600


@pytest.fixture()
def chat(world):
    made = world.chat("ann", "ben", "cyd", "dee")
    world.do("ann", "PUT", f"/{made}/tools", json=ON)
    return made


def _poll(world, chat, who="ben", expect=200, **body):
    body = {"question": "which route?", "options": ["canal", "park", "lookout"],
            "closes_at": int(time.time()) + HOUR, **body}  # fmt: skip
    return world.do(who, "POST", f"/{chat}/polls", expect, json=body).get("id")


def _seen(world, chat, message_id, who="cyd", key="poll"):
    rows = world.do(who, "GET", f"/{chat}/messages")["messages"]
    return next(m for m in rows if m["id"] == message_id)[key]


def _close(world, poll_id):
    world.db.get(GroupPoll, poll_id).closes_at = int(time.time()) - 1
    world.db.commit()


# ── Polls ────────────────────────────────────────────────────────────


def test_polls_need_the_tool(world):
    plain = world.chat("ann", "ben")
    _poll(world, plain, expect=403)


def test_a_poll_is_secret_until_it_closes_then_shows_totals(world, chat):
    poll = _poll(world, chat)
    world.do("cyd", "PUT", f"/{chat}/polls/{poll}/ballot", json={"choice": 1})
    world.do("dee", "PUT", f"/{chat}/polls/{poll}/ballot", json={"choice": 1})
    world.do("ann", "PUT", f"/{chat}/polls/{poll}/ballot", json={"choice": 0})
    for who in ("ben", "ann", "cyd"):  # the asker and the owner see no more than anyone
        seen = _seen(world, chat, poll, who)
        assert seen["totals"] is None and seen["closed"] is False
    assert _seen(world, chat, poll, "cyd")["my_choice"] == 1
    _close(world, poll)
    seen = _seen(world, chat, poll, "ben")
    assert seen["closed"] is True and seen["totals"] == [1, 2, 0] and seen["my_choice"] is None


def test_an_answer_can_change_or_be_taken_back_until_close(world, chat):
    poll = _poll(world, chat)
    world.do("cyd", "PUT", f"/{chat}/polls/{poll}/ballot", json={"choice": 0})
    world.do("cyd", "PUT", f"/{chat}/polls/{poll}/ballot", json={"choice": 2})
    world.do("dee", "PUT", f"/{chat}/polls/{poll}/ballot", json={"choice": 2})
    world.do("dee", "PUT", f"/{chat}/polls/{poll}/ballot", json={"choice": None})
    _close(world, poll)
    assert _seen(world, chat, poll)["totals"] == [0, 0, 1]
    world.do("cyd", "PUT", f"/{chat}/polls/{poll}/ballot", 403, json={"choice": 0})


def test_poll_shapes_are_checked(world, chat):
    _poll(world, chat, expect=422, options=["only one"])
    _poll(world, chat, expect=400, options=["same", "Same"])
    _poll(world, chat, expect=400, closes_at=int(time.time()) + 8 * 24 * HOUR)
    _poll(world, chat, expect=400, closes_at=int(time.time()))
    poll = _poll(world, chat)
    world.do("cyd", "PUT", f"/{chat}/polls/{poll}/ballot", 400, json={"choice": 5})


def test_only_the_asker_cancels_and_a_cancelled_poll_shows_no_totals(world, chat):
    poll = _poll(world, chat)
    world.do("cyd", "PUT", f"/{chat}/polls/{poll}/ballot", json={"choice": 0})
    world.do("ann", "POST", f"/{chat}/polls/{poll}/cancel", 403)
    world.do("ben", "POST", f"/{chat}/polls/{poll}/cancel")
    seen = _seen(world, chat, poll)
    assert seen["cancelled"] is True and seen["closed"] is True and seen["totals"] is None


def test_a_poll_goes_where_it_was_asked(world, chat):
    walks = world.do("ann", "POST", f"/{chat}/channels", json={"name": "walks"})["id"]
    poll = _poll(world, chat, channel_id=walks)
    rows = world.do("cyd", "GET", f"/{chat}/messages", params={"channel": walks})["messages"]
    assert rows[-1]["id"] == poll and rows[-1]["kind"] == "poll"
    assert rows[-1]["text"] == "which route?"


def test_a_removed_poll_hides_its_details(world, chat):
    poll = _poll(world, chat)
    world.do("ann", "POST", f"/{chat}/messages/{poll}/remove", json={"rule": "site:spam"})
    assert _seen(world, chat, poll) is None


def test_slow_mode_counts_a_poll_as_a_message(world, chat):
    world.do("ann", "PUT", f"/{chat}/channels/0/slow", json={"seconds": 300, "rule": "site:spam"})
    world.say("ben", chat, "hi")
    _poll(world, chat, expect=429)


# ── Events ───────────────────────────────────────────────────────────


def _event(world, chat, who="ben", expect=200, **body):
    start = int(time.time()) + 24 * HOUR
    body = {"title": "saturday walk", "starts_at": start, "ends_at": start + 2 * HOUR,
            "time_zone": "America/Chicago", "location": "west gate", **body}  # fmt: skip
    return world.do(who, "POST", f"/{chat}/events", expect, json=body).get("id")


def test_rsvps_are_private_and_the_host_sees_totals_only_from_three(world, chat):
    event = _event(world, chat)
    world.do("cyd", "PUT", f"/{chat}/events/{event}/rsvp", json={"answer": "going"})
    world.do("dee", "PUT", f"/{chat}/events/{event}/rsvp", json={"answer": "maybe"})
    assert _seen(world, chat, event, "ben", "event")["host_totals"] is None
    world.do("ann", "PUT", f"/{chat}/events/{event}/rsvp", json={"answer": "cant"})
    host = _seen(world, chat, event, "ben", "event")
    assert host["host_totals"] == {"going": 1, "maybe": 1}
    member = _seen(world, chat, event, "cyd", "event")
    assert member["host_totals"] is None and member["my_answer"] == "going"
    assert member["time_zone"] == "America/Chicago" and member["location"] == "west gate"


def test_an_answer_can_be_cleared(world, chat):
    event = _event(world, chat)
    world.do("cyd", "PUT", f"/{chat}/events/{event}/rsvp", json={"answer": "going"})
    world.do("cyd", "PUT", f"/{chat}/events/{event}/rsvp", json={"answer": None})
    assert _seen(world, chat, event, "cyd", "event")["my_answer"] is None


def test_a_new_time_asks_everyone_who_answered_to_check_privately(world, chat):
    event = _event(world, chat)
    for who, answer in (("cyd", "going"), ("dee", "cant")):
        world.do(who, "PUT", f"/{chat}/events/{event}/rsvp", json={"answer": answer})
    row = world.db.get(GroupEvent, event)
    later = row.starts_at + HOUR
    world.do(
        "cyd",
        "PUT",
        f"/{chat}/events/{event}",
        403,
        json={"starts_at": later, "ends_at": later + HOUR},
    )
    world.do("ben", "PUT", f"/{chat}/events/{event}", json={"starts_at": later, "ends_at": later + HOUR, "location": "west gate"})  # fmt: skip
    seen = _seen(world, chat, event, "cyd", "event")
    assert seen["reconfirm"] is True and seen["change_note"] == "time changed"
    told = {n.user_id for n in world.db.query(Notification).filter_by(kind="chat_event").all()}
    assert told == {world.users["cyd"].id, world.users["dee"].id}
    world.do("cyd", "PUT", f"/{chat}/events/{event}/rsvp", json={"answer": "going"})
    assert _seen(world, chat, event, "cyd", "event")["reconfirm"] is False


def test_event_times_and_zones_are_checked(world, chat):
    _event(world, chat, expect=400, time_zone="Mars/Olympus")
    start = int(time.time()) + HOUR
    _event(world, chat, expect=400, starts_at=start, ends_at=start)
    _event(
        world, chat, expect=400, starts_at=start + 400 * 24 * HOUR, ends_at=start + 401 * 24 * HOUR
    )


def test_a_called_off_event_takes_no_more_answers(world, chat):
    event = _event(world, chat)
    world.do("cyd", "PUT", f"/{chat}/events/{event}/rsvp", json={"answer": "going"})
    world.do("cyd", "POST", f"/{chat}/events/{event}/cancel", 403)
    world.do("ben", "POST", f"/{chat}/events/{event}/cancel")
    assert _seen(world, chat, event, "cyd", "event")["cancelled"] is True
    world.do("dee", "PUT", f"/{chat}/events/{event}/rsvp", 403, json={"answer": "going"})
