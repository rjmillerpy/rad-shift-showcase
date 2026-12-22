"""Tests for app/learning/library.py, through /learning/library."""

from app.posts.models import PostSave, PostTopic


def _save(db, user, post, topics=(), at=0):
    db.add(PostSave(user_id=user.id, post_id=post.id, created_at=at))
    db.add_all(PostTopic(post_id=post.id, topic=topic) for topic in topics)
    db.commit()


def test_groups_saves_by_their_most_shared_topic(client, db_session, reader, create_post, author):
    user, headers = reader
    rain = create_post(author, text="where the rain goes")
    river = create_post(author, text="the river under our feet")
    birds = create_post(author, text="the heron again")
    loose = create_post(author, text="no topic here")
    _save(db_session, user, rain, ["streets", "water"], at=3)
    _save(db_session, user, river, ["water"], at=2)
    _save(db_session, user, birds, ["birds"], at=1)
    _save(db_session, user, loose, at=0)
    library = client.get("/learning/library", headers=headers).json()
    assert [(g["topic"], [s["post_id"] for s in g["saves"]]) for g in library["topics"]] == [
        ("water", [rain.id, river.id]),
        ("birds", [birds.id]),
    ]
    assert [s["post_id"] for s in library["other"]] == [loose.id]
    first = library["topics"][0]["saves"][0]
    assert [c["post_id"] for c in first["connects_to"]] == [river.id]


def test_a_quote_connects_to_what_it_quotes(client, db_session, reader, create_post, author):
    user, headers = reader
    original = create_post(author, text="the old map")
    quoting = create_post(author, text="look at the blue line", parent_post_id=original.id)
    _save(db_session, user, original)
    _save(db_session, user, quoting)
    other = client.get("/learning/library", headers=headers).json()["other"]
    by_id = {save["post_id"]: save for save in other}
    assert [c["post_id"] for c in by_id[quoting.id]["connects_to"]] == [original.id]


def test_marks_what_comes_back(client, db_session, reader, post):
    _, headers = reader
    client.post("/learning/cards", json={"post_id": post.id}, headers=headers)
    other = client.get("/learning/library", headers=headers).json()["other"]
    assert [(s["post_id"], s["coming_back"]) for s in other] == [(post.id, True)]


def test_only_your_own_saves(client, db_session, reader, create_user, post):
    _, headers = reader
    _save(db_session, create_user(username="someone"), post, ["water"])
    assert client.get("/learning/library", headers=headers).json() == {"topics": [], "other": []}
