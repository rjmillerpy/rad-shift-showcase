"""Reports carry the context, and only what the reporter could read."""

from app.admin.models import Report


def test_a_reported_message_keeps_its_surroundings_even_if_deleted(world, db_session):
    chat = world.chat("ann", "ben")
    world.say("ann", chat, "hi ben")
    bad = world.say("ben", chat, "I will find you")
    world.say("ann", chat, "stop")
    reason = {"json": {"reason": "threat"}}
    assert world.do("ann", "POST", f"/{chat}/messages/{bad}/report", **reason) == {
        "status": "created"
    }
    world.do("ben", "DELETE", f"/{chat}/messages/{bad}")
    report = db_session.query(Report).one()
    assert report.reported_user_id == world.users["ben"].id
    lines = report.evidence.splitlines()
    assert [line for line in lines if line.startswith(">>>")][0].endswith("ben: I will find you")
    assert "hi ben" in report.evidence and "stop" in report.evidence


def test_context_stops_at_what_the_reporter_could_read(world, db_session):
    chat = world.chat("ann", "ben")
    world.say("ann", chat, "before cyd came")
    world.do("ann", "POST", f"/{chat}/invitations", json={"usernames": ["cyd"]})
    world.accept("cyd", chat)
    bad = world.say("ben", chat, "rude")
    world.do("cyd", "POST", f"/{chat}/messages/{bad}/report", json={"reason": "x"})
    assert "before cyd came" not in db_session.query(Report).one().evidence


def test_people_and_chats(world, db_session):
    chat, other = world.chat("ann", "ben"), world.chat("ben", "ann")
    world.say("ben", chat, "buy my coins")
    reason = {"json": {"reason": "scam"}}
    for where in (chat, other):
        assert (
            world.do("ann", "POST", f"/{where}/members/ben/report", **reason)["status"] == "created"
        )
    assert world.do("ann", "POST", f"/{chat}/members/ben/report", **reason)["status"] == "updated"
    world.do("ann", "POST", f"/{chat}/report", **reason)
    world.do("ann", "POST", f"/{chat}/members/cyd/report", 404, **reason)
    kinds = sorted((r.target_type, r.group_chat_id) for r in db_session.query(Report))
    assert kinds == [("chat", chat), ("chat_member", chat), ("chat_member", other)]


def test_not_your_own_nor_a_system_line(world):
    chat = world.chat("ann")
    mine = world.say("ann", chat, "hi")
    for message in (mine, world.read("ann", chat)[0]["id"]):
        world.do("ann", "POST", f"/{chat}/messages/{message}/report", 400, json={"reason": "x"})
