"""Deleted means deleted, after the 30 days it's kept for reports."""

import time

import pytest

from app.admin.models import Report
from app.groups import janitor
from app.groups.constants import KEEP_SECONDS
from app.groups.models import GroupChat, GroupMessage

LONG_AGO = int(time.time()) - KEEP_SECONDS - 60


@pytest.fixture()
def gone(monkeypatch):
    urls = []
    monkeypatch.setattr(janitor, "delete_public_object", urls.append)
    return urls


def test_deleted_messages_go_for_good_unless_a_report_waits(world, db_session, gone):
    chat = world.chat("ann", "ben")
    ids = [world.say("ben", chat, t) for t in ("old", "reported", "recent")]
    world.do("ann", "POST", f"/{chat}/messages/{ids[1]}/report", json={"reason": "x"})
    for i, at in zip(ids, (LONG_AGO, LONG_AGO, int(time.time())), strict=True):
        db_session.get(GroupMessage, i).deleted_at = at
    db_session.get(GroupMessage, ids[0]).image_url = "https://b/pic.png"
    db_session.commit()
    janitor.tidy(db_session)
    left = {i for (i,) in db_session.query(GroupMessage.id)}
    assert ids[0] not in left and {ids[1], ids[2]} <= left
    assert gone == ["https://b/pic.png"]
    db_session.query(Report).one().status = "dismissed"
    db_session.commit()
    janitor.tidy(db_session)
    assert db_session.get(GroupMessage, ids[1]) is None


def test_ended_chats_go_but_not_while_a_fork_shows_their_history(world, db_session, gone):
    chat = world.chat("ann", "ben")
    world.say("ann", chat, "hi")
    fork = world.do("ben", "POST", f"/{chat}/fork", json={"name": "two"})["id"]
    world.do("ann", "POST", f"/{chat}/end")
    db_session.get(GroupChat, chat).ended_at = LONG_AGO
    db_session.commit()
    janitor.tidy(db_session)
    assert world.texts("ben", fork) == ["hi"]
    db_session.get(GroupChat, fork).ended_at = LONG_AGO
    db_session.commit()
    janitor.tidy(db_session)
    janitor.tidy(db_session)
    db_session.expire_all()
    assert db_session.query(GroupChat).count() == db_session.query(GroupMessage).count() == 0


def test_the_thread_survives_a_failure(monkeypatch):
    runs = []
    monkeypatch.setattr(janitor, "EVERY_SECONDS", 0.001)

    def boom(db):
        runs.append(1)
        raise RuntimeError

    monkeypatch.setattr(janitor, "tidy", boom)
    worker = janitor.Janitor()
    worker.start()
    deadline = time.time() + 5
    while len(runs) < 2 and time.time() < deadline:
        time.sleep(0.01)
    worker.stop()
    assert len(runs) >= 2
