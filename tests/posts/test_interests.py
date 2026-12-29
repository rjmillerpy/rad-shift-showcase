"""What the feed learned you like, and why (app/posts/interests.py)."""

from app.posts import tailoring
from app.posts.interests import learned_interests, reason
from app.posts.models import PostLike, PostSave


def test_reason_reads_plainly():
    assert (
        reason({"liked": 6, "saved": 2, "shared": 0}) == "you liked 6 posts and saved 2 about this"
    )
    assert reason({"liked": 1}) == "you liked 1 post about this"
    assert reason({"liked": 3, "saved": 1, "reposted": 2}) == (
        "you liked 3 posts, saved 1 and reposted 2 about this"
    )
    assert reason({}) == "you added this yourself"


def _react(db, model, user, post):
    db.add(model(user_id=user.id, post_id=post.id))
    db.commit()


def test_matches_what_the_ranking_learned(create_user, create_post, db_session):
    author, me = create_user(username="int_author"), create_user(username="int_me")
    climbing = [
        create_post(user=author, text=f"c{n}", metadata={"tags": ["climbing"]}) for n in range(3)
    ]
    film = create_post(user=author, text="f", metadata={"tags": ["film"]})
    for post in climbing:
        _react(db_session, PostLike, me, post)
    _react(db_session, PostSave, me, climbing[0])
    _react(db_session, PostLike, me, film)
    me.algo_settings = {"preferred_categories": ["film"]}
    db_session.commit()

    got = learned_interests(me, db_session)

    assert [t["topic"] for t in got] == list(tailoring.interests_of(me, db_session))
    first = got[0]
    assert first["topic"] == "climbing" and first["strength"] == 1
    assert first["counts"]["liked"] == 3 and first["counts"]["saved"] == 1
    assert first["reason"] == "you liked 3 posts and saved 1 about this"
    assert got[1]["level"] == "more" and got[1]["strength"] == 0.25


def test_nothing_learned_yet(create_user, db_session):
    assert learned_interests(create_user(username="int_new"), db_session) == []


def test_endpoint(client, create_user, create_post, db_session, auth_header):
    author, me = create_user(username="int_a2"), create_user(username="int_me2")
    _react(db_session, PostLike, me, create_post(user=author, metadata={"tags": ["birds"]}))
    body = client.get("/profile/me/interests", headers=auth_header("int_me2")).json()
    assert body["reactions_counted"] == tailoring.INTEREST_REACTIONS
    assert body["topics"][0]["topic"] == "birds"


def test_endpoint_needs_sign_in(client):
    assert client.get("/profile/me/interests").status_code == 401


def test_levels_read_settings_the_way_the_ranking_does(create_user, create_post, db_session):
    author, me = create_user(username="int_a2"), create_user(username="int_me2")
    for tag in ("climbing", "film"):
        _react(
            db_session, PostLike, me, create_post(user=author, text=tag, metadata={"tags": [tag]})
        )
    me.algo_settings = {"preferred_categories": ["#Climbing"], "less_categories": ["FILM"]}
    db_session.commit()
    levels = {t["topic"]: t["level"] for t in learned_interests(me, db_session)}
    assert levels["climbing"] == "more"  # less topics are left out of the list
    assert "film" not in levels
