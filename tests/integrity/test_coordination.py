"""Lockstep detection, damping and review (app/integrity), and automated labels."""

import time

from app.admin import chain
from app.admin.models import AdminAction
from app.integrity import coordination
from app.integrity.models import CLEARED, OPEN, CoordinationCluster
from app.posts.feeds import get_algo_posts_formatted
from app.posts.models import PostLike

NOW = int(time.time())
HOUR = 3600


def _like(db_session, user, post, when):
    db_session.add(PostLike(user_id=user.id, post_id=post.id, created_at=when))
    post.likes = (post.likes or 0) + 1


def _ring(db_session, create_user, create_post, *, gap, names=("r1", "r2", "r3", "r4")):
    """Accounts liking the same 6 posts, `gap` seconds apart from each other."""
    author = create_user(username=f"author_{names[0]}")
    ring = [create_user(username=n) for n in names]
    posts = [create_post(author, text=f"post {i}", unix_timestamp=NOW - 3 * HOUR) for i in range(6)]
    for i, post in enumerate(posts):
        start = NOW - 2 * HOUR + i * 600
        for k, member in enumerate(ring):
            _like(db_session, member, post, start + k * gap)
    db_session.commit()
    return ring, posts


def test_a_ring_reacting_within_seconds_is_found(db_session, create_user, create_post):
    ring, _ = _ring(db_session, create_user, create_post, gap=20)
    found = coordination.find_clusters(db_session, NOW)
    assert found == [(sorted(u.id for u in ring), 6)]


def test_people_who_like_the_same_posts_hours_apart_are_not(db_session, create_user, create_post):
    _ring(db_session, create_user, create_post, gap=2 * HOUR)
    assert coordination.find_clusters(db_session, NOW) == []


def test_two_accounts_in_lockstep_are_not_a_cluster(db_session, create_user, create_post):
    _ring(db_session, create_user, create_post, gap=20, names=("pair1", "pair2"))
    assert coordination.find_clusters(db_session, NOW) == []


def test_a_few_shared_posts_are_not_enough(db_session, create_user, create_post):
    author = create_user(username="author")
    trio = [create_user(username=n) for n in ("a1", "a2", "a3")]
    for i in range(coordination.MIN_SHARED - 1):
        post = create_post(author, text=f"p{i}", unix_timestamp=NOW - HOUR)
        for k, member in enumerate(trio):
            _like(db_session, member, post, NOW - HOUR + k * 10)
    db_session.commit()
    assert coordination.find_clusters(db_session, NOW) == []


def test_old_reactions_are_left_out(db_session, create_user, create_post):
    _ring(db_session, create_user, create_post, gap=20)
    later = NOW + (coordination.LOOKBACK_DAYS + 1) * 86_400
    assert coordination.find_clusters(db_session, later) == []


def test_detect_records_a_cluster_once(db_session, create_user, create_post):
    _ring(db_session, create_user, create_post, gap=20)
    assert coordination.detect(db_session, NOW) == 1
    assert coordination.detect(db_session, NOW) == 0
    (cluster,) = db_session.query(CoordinationCluster).all()
    assert cluster.status == OPEN and cluster.shared_posts == 6


def test_a_rings_likes_stop_counting_until_a_moderator_clears_it(
    client, db_session, create_user, create_post, auth_header
):
    _, posts = _ring(db_session, create_user, create_post, gap=20)
    boosted = posts[0]  # 4 likes from the ring
    others = [create_user(username=f"fan{i}") for i in range(3)]
    honest = create_post(others[0], text="liked by three people", unix_timestamp=NOW - 3 * HOUR)
    for k, fan in enumerate(others):
        _like(db_session, fan, honest, NOW - HOUR - k * HOUR)
    db_session.commit()

    def order():
        ids = [p.id for p in get_algo_posts_formatted(db_session, None, limit=50)[0]]
        return ids.index(boosted.id) < ids.index(honest.id)

    assert order()  # 4 likes beat 3
    coordination.detect(db_session, NOW)
    assert not order()  # the ring's 4 no longer count

    create_user(username="mod", is_admin=True)
    (cluster,) = db_session.query(CoordinationCluster).all()
    listed = client.get("/integrity/clusters", headers=auth_header("mod")).json()["clusters"]
    assert listed[0]["members"] == ["r1", "r2", "r3", "r4"]
    cleared = client.post(f"/integrity/clusters/{cluster.id}/clear", headers=auth_header("mod"))
    assert cleared.status_code == 200 and cleared.json()["status"] == CLEARED
    db_session.expire_all()
    assert order()  # counted again
    logged = db_session.query(AdminAction).filter_by(action_type="cleared_coordination").one()
    assert logged.target_id == cluster.id and chain.verify(db_session) is None
    again = client.post(f"/integrity/clusters/{cluster.id}/confirm", headers=auth_header("mod"))
    assert again.status_code == 400


def test_only_admins_review_clusters(client, create_user, auth_header):
    create_user(username="someone")
    assert client.get("/integrity/clusters", headers=auth_header("someone")).status_code == 403


def test_likes_record_when_they_happened(client, db_session, create_user, create_post, auth_header):
    author = create_user(username="author")
    create_user(username="fan")
    post = create_post(author)
    assert client.post(f"/posts/like/{post.id}", headers=auth_header("fan")).status_code == 200
    like = db_session.query(PostLike).one()
    assert abs(like.created_at - time.time()) < 60


def test_generator_accounts_are_labelled_automated(
    client, db_session, create_user, create_post, auth_header
):
    from app.generators.templates import _make_bot

    bot = _make_bot("Daily News", db_session)
    assert bot.is_automated
    create_post(bot, text="today's headlines")
    person = create_user(username="person")
    create_post(person, text="my own words")
    posts = client.get("/posts/").json()
    flags = {p["username"]: p["automated"] for p in posts["posts"]}
    assert flags == {bot.username: True, "person": False}
    assert client.get(f"/profile/{bot.username}").json()["automated"] is True
    assert client.get("/profile/person").json()["automated"] is False
