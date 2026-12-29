"""Why am I seeing this (app/posts/why.py)."""

from app.auth.models import followers
from app.posts.models import PostLike


def _why(client, post_id, headers=None):
    return client.get(f"/posts/{post_id}/why", headers=headers).json()["reasons"]


def test_names_the_follow_the_topic_and_what_you_learned(
    client, create_user, create_post, auth_header, db_session
):
    author, me = create_user(username="why_author"), create_user(username="why_me")
    post = create_post(user=author, text="new route", metadata={"tags": ["climbing", "birds"]})
    earlier = create_post(user=author, text="earlier", metadata={"tags": ["birds"]})
    db_session.add(PostLike(user_id=me.id, post_id=earlier.id))
    db_session.execute(followers.insert().values(follower_id=me.id, followed_id=author.id))
    me.algo_settings = {"preferred_categories": ["climbing"], "randomness": 0}
    db_session.commit()
    got = _why(client, post.id, auth_header("why_me"))
    assert got == [
        "you follow @why_author",
        'it\'s about climbing, set to "more" in your topics',
        "you've reacted to a lot of posts about birds lately",
    ]


def test_says_when_a_boost_is_smaller_than_usual(
    client, create_user, create_post, auth_header, db_session
):
    author, me = create_user(username="why_a2"), create_user(username="why_me2")
    post = create_post(user=author, text="x")
    db_session.execute(followers.insert().values(follower_id=me.id, followed_id=author.id))
    me.algo_settings = {"followed_boost": 0.2, "randomness": 0}
    db_session.commit()
    assert _why(client, post.id, auth_header("why_me2")) == [
        "you follow @why_a2 (boosted less than usual)"
    ]


def test_algorithm_off(client, create_user, create_post, auth_header, db_session):
    post = create_post(user=create_user(username="why_a3"))
    me = create_user(username="why_me3")
    me.algo_settings = {"no_algorithm": True}
    db_session.commit()
    assert _why(client, post.id, auth_header("why_me3")) == [
        "you turned the algorithm off: newest first from people you follow"
    ]


def test_own_post_and_signed_out(client, create_user, create_post, auth_header):
    post = create_post(user=create_user(username="why_mine"))
    assert _why(client, post.id, auth_header("why_mine")) == ["it's your own post"]
    assert "signed out" in _why(client, post.id)[0]


def test_nothing_special(client, create_user, create_post, auth_header, db_session):
    post = create_post(user=create_user(username="why_a4"))
    me = create_user(username="why_me4")
    me.algo_settings = {"randomness": 0}
    db_session.commit()
    assert _why(client, post.id, auth_header("why_me4")) == [
        "it's recent, and nothing in your settings pushed it down"
    ]


def test_a_hidden_post_is_not_explained(client, create_user, create_post, auth_header):
    create_user(username="why_me5")
    assert client.get("/posts/999999/why", headers=auth_header("why_me5")).status_code == 404


def test_names_a_less_topic_and_a_frozen_list(
    client, create_user, create_post, auth_header, db_session
):
    post = create_post(user=create_user(username="why_a6"), text="x", metadata={"tags": ["golf"]})
    me = create_user(username="why_me6")
    me.algo_settings = {"less_categories": ["golf"], "randomness": 0}
    db_session.commit()
    got = _why(client, post.id, auth_header("why_me6"))
    assert got == ["it's about golf, set to \"less\" in your topics, so it's pushed down"]
    me.algo_settings = {"list_mode": "frozen", "frozen_topics": {"golf": 1.0}, "randomness": 0}
    db_session.commit()
    assert _why(client, post.id, auth_header("why_me6")) == ["golf is in the topic list you froze"]


def test_reactions_only_when_they_count(client, create_user, create_post, auth_header, db_session):
    post = create_post(user=create_user(username="why_a7"), text="x")
    post.likes = 50
    me = create_user(username="why_me7")
    me.algo_settings = {"engagement_enabled": False, "randomness": 0}
    db_session.commit()
    assert "reactions" not in " ".join(_why(client, post.id, auth_header("why_me7")))


def test_only_reactions_that_count_are_counted(
    client, create_user, create_post, auth_header, db_session
):
    post = create_post(user=create_user(username="why_a8"), text="x")
    post.likes = 50
    me = create_user(username="why_me8")
    me.algo_settings = {"like_weight": 0, "save_weight": 1, "randomness": 0}
    db_session.commit()
    assert "reactions" not in " ".join(_why(client, post.id, auth_header("why_me8")))
