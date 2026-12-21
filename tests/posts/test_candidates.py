"""The home feed scores the newest posts plus unseen popular older ones (app/posts/candidates.py)."""

import time

import pytest

from app.posts import candidates
from app.posts.feeds import get_algo_posts_formatted
from app.posts.models import PostSeen
from app.posts.purge import purge_posts

DAY = 86_400


@pytest.fixture()
def small_windows(monkeypatch):
    monkeypatch.setattr(candidates, "RECENT_CANDIDATES", 3)
    monkeypatch.setattr(candidates, "TOP_CANDIDATES", 1)


@pytest.fixture()
def town(db_session, create_user, create_post):
    author = create_user(username="author")
    reader = create_user(username="reader")
    now = int(time.time())
    old_hit = create_post(author, text="old hit", unix_timestamp=now - 60 * DAY)
    old_hit.likes = 50
    old_dud = create_post(author, text="old dud", unix_timestamp=now - 50 * DAY)
    old_dud.likes = 5  # less than the hit, more than the new posts
    new = [
        create_post(author, text=f"new {n}", unix_timestamp=now - n * 600 - DAY) for n in range(3)
    ]
    db_session.commit()
    return author, reader, old_hit, old_dud, new


def _texts(db_session, viewer):
    posts, _ = get_algo_posts_formatted(db_session, viewer, limit=50)
    return {p.text for p in posts}


def test_the_newest_and_the_top_unseen_are_scored(db_session, town, small_windows):
    _, reader, *_ = town
    assert _texts(db_session, reader) == {"old hit", "new 0", "new 1", "new 2"}
    assert _texts(db_session, None) == {"old hit", "new 0", "new 1", "new 2"}


def test_a_seen_popular_post_is_not_offered_again(db_session, town, small_windows):
    _, reader, old_hit, *_ = town
    assert candidates.record_seen(reader, [old_hit.id], db_session) == 1

    # The next most engaged older post takes its place; signed out still sees the hit.
    assert _texts(db_session, reader) == {"old dud", "new 0", "new 1", "new 2"}
    assert "old hit" in _texts(db_session, None)


def test_seen_recent_posts_stay(db_session, town, small_windows):
    _, reader, _, _, new = town
    candidates.record_seen(reader, [p.id for p in new], db_session)
    assert {"new 0", "new 1", "new 2"} <= _texts(db_session, reader)


def test_your_own_new_post_is_always_scored(db_session, town, small_windows, create_post):
    _, reader, *_ = town
    mine = create_post(reader, text="mine", unix_timestamp=int(time.time()) - 10)
    for n in range(5):  # newer posts by others push it out of the newest three
        create_post(town[0], text=f"newer {n}", unix_timestamp=int(time.time()))
    assert "mine" in _texts(db_session, reader)
    assert mine.id


def test_recording_is_idempotent_capped_and_ignores_unknown_posts(db_session, town):
    _, reader, old_hit, old_dud, _ = town
    assert candidates.record_seen(reader, [old_hit.id, old_hit.id, 999_999], db_session) == 1
    assert candidates.record_seen(reader, [old_hit.id, old_dud.id], db_session) == 1
    assert db_session.query(PostSeen).filter_by(user_id=reader.id).count() == 2
    assert candidates.record_seen(reader, [], db_session) == 0


def test_old_seen_rows_are_forgotten(db_session, town):
    _, reader, old_hit, *_ = town
    candidates.record_seen(reader, [old_hit.id], db_session)
    db_session.query(PostSeen).update({PostSeen.seen_at: 1})
    db_session.commit()
    candidates.forget_old_seen(db_session)
    assert db_session.query(PostSeen).count() == 0


def test_seen_rows_go_with_a_purged_post(db_session, town):
    _, reader, old_hit, *_ = town
    candidates.record_seen(reader, [old_hit.id], db_session)
    old_hit.deleted_at = 1
    db_session.commit()
    purge_posts(db_session)
    assert db_session.query(PostSeen).count() == 0


def test_the_endpoint(client, auth_header, db_session, town):
    _, _, old_hit, *_ = town
    auth_header = auth_header("reader")
    assert client.post("/posts/seen", json={"post_ids": [old_hit.id]}).status_code == 401
    ok = client.post("/posts/seen", json={"post_ids": [old_hit.id]}, headers=auth_header)
    assert ok.status_code == 204
    too_many = client.post("/posts/seen", json={"post_ids": list(range(101))}, headers=auth_header)
    assert too_many.status_code == 422
    assert client.post("/posts/seen", json={"ids": [1]}, headers=auth_header).status_code == 422
