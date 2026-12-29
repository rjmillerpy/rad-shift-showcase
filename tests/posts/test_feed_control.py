"""Full control of your feed: the reader's own settings (roadmap Phase 3)."""

import time
from types import SimpleNamespace

import pytest

from app.auth.models import followers
from app.learning import other_side
from app.posts import tailoring
from app.posts.interests import learned_interests
from app.posts.models import PostLaugh, PostLike
from app.posts.tailoring import Tailoring, interests_of, limit_runs


def _p(n, author):
    return SimpleNamespace(id=n, user_id=author)


class TestLimitRuns:
    def test_no_limit_keeps_the_order(self):
        page = [_p(1, "a"), _p(2, "a"), _p(3, "a")]
        assert limit_runs(page, 0) == page

    def test_spreads_one_author(self):
        page = [_p(1, "a"), _p(2, "a"), _p(3, "a"), _p(4, "b"), _p(5, "c")]
        assert [p.id for p in limit_runs(page, 2)] == [1, 2, 4, 3, 5]

    def test_one_author_left_goes_at_the_end(self):
        page = [_p(1, "a"), _p(2, "a"), _p(3, "a")]
        assert [p.id for p in limit_runs(page, 1)] == [1, 2, 3]


class TestReadingSettings:
    def test_defaults_are_what_the_feed_always_did(self):
        t = Tailoring.from_settings({})
        assert (t.preferred_boost, t.followed_strength, t.interest_boost) == (
            tailoring.PREFERRED_BOOST,
            tailoring.FOLLOWED_BOOST,
            tailoring.INTEREST_BOOST,
        )
        assert t.learn_from == tailoring.LEARN_KINDS and t.learns

    def test_sizes_are_kept_in_range(self):
        t = Tailoring.from_settings({"preferred_boost": 99, "followed_boost": -1})
        assert t.preferred_boost == tailoring.MAX_TOPIC_BOOST and t.followed_strength == 0

    def test_nonsense_falls_back(self):
        t = Tailoring.from_settings({"interest_boost": "lots", "learn_from": "likes"})
        assert t.interest_boost == tailoring.INTEREST_BOOST
        assert t.learn_from == tailoring.LEARN_KINDS

    @pytest.mark.parametrize(
        "settings", [{"learning_paused": True}, {"no_algorithm": True}, {"learn_from": []}]
    )
    def test_what_stops_learning(self, settings):
        assert not Tailoring.from_settings(settings).learns


@pytest.fixture()
def reader(create_user, create_post, db_session):
    author, me = create_user(username="fc_author"), create_user(username="fc_me")
    liked = create_post(user=author, text="liked", metadata={"tags": ["birds"]})
    laughed = create_post(user=author, text="laughed", metadata={"tags": ["jokes"]})
    db_session.add(PostLike(user_id=me.id, post_id=liked.id))
    db_session.add(PostLaugh(user_id=me.id, post_id=laughed.id))
    db_session.commit()
    return me


class TestLearning:
    def test_every_kind_teaches_by_default(self, reader, db_session):
        assert set(interests_of(reader, db_session)) == {"birds", "jokes"}

    def test_only_the_kinds_chosen(self, reader, db_session):
        reader.algo_settings = {"learn_from": ["liked"]}
        db_session.commit()
        assert set(interests_of(reader, db_session)) == {"birds"}
        assert [t["topic"] for t in learned_interests(reader, db_session)] == ["birds"]

    @pytest.mark.parametrize("settings", [{"learning_paused": True}, {"no_algorithm": True}])
    def test_paused_or_off_learns_nothing(self, reader, db_session, settings):
        reader.algo_settings = settings
        db_session.commit()
        assert interests_of(reader, db_session) == {}
        assert learned_interests(reader, db_session) == []


def _feed(client, auth_header, name):
    return [p["text"] for p in client.get("/posts/algo", headers=auth_header(name)).json()["posts"]]


class TestTheFeed:
    def test_no_algorithm_is_newest_first_from_people_you_follow(
        self, client, create_user, create_post, auth_header, db_session
    ):
        friend, stranger = create_user(username="fc_friend"), create_user(username="fc_stranger")
        me = create_user(username="fc_reader")
        create_post(user=friend, text="older friend post", unix_timestamp=1_700_000_000)
        create_post(user=stranger, text="stranger post", unix_timestamp=1_700_000_100)
        create_post(user=friend, text="newer friend post", unix_timestamp=1_700_000_200)
        db_session.execute(followers.insert().values(follower_id=me.id, followed_id=friend.id))
        me.algo_settings = {"no_algorithm": True}
        db_session.commit()
        assert _feed(client, auth_header, "fc_reader") == ["newer friend post", "older friend post"]

    def test_own_new_post_on_top_can_be_turned_off(
        self, client, create_user, create_post, auth_header, db_session
    ):
        other, me = create_user(username="fc_other"), create_user(username="fc_poster")
        popular = create_post(
            user=other, text="popular post", unix_timestamp=int(time.time()) - 600
        )
        popular.likes = popular.saves = popular.shares = 500
        create_post(user=me, text="my new post")
        db_session.commit()
        assert _feed(client, auth_header, "fc_poster")[0] == "my new post"
        me.algo_settings = {"own_post_on_top": False}
        db_session.commit()
        assert _feed(client, auth_header, "fc_poster")[0] == "popular post"

    def test_other_side_can_be_turned_off(self, create_user, db_session):
        me = create_user(username="fc_os")
        me.algo_settings = {"other_side": False}
        db_session.commit()
        assert other_side.todays_post(me, db_session) is None


class TestSettingsApi:
    def test_new_settings_have_todays_defaults(self, client, create_user, auth_header):
        create_user(username="fc_api")
        got = client.get("/profile/me/algo-settings", headers=auth_header("fc_api")).json()
        assert got["no_algorithm"] is False and got["max_in_a_row"] == 0
        assert got["preferred_boost"] == tailoring.PREFERRED_BOOST
        assert got["learn_from"] == list(tailoring.LEARN_KINDS)
        assert got["own_post_on_top"] and got["other_side"] and got["daily_picks"]

    @pytest.mark.parametrize(
        "body",
        [{"preferred_boost": 9}, {"learn_from": ["stared"]}, {"max_in_a_row": 50},
         {"interest_boost": -1}],
    )  # fmt: skip
    def test_out_of_range_is_refused(self, client, create_user, auth_header, body):
        create_user(username="fc_bad")
        resp = client.put("/profile/me/algo-settings", json=body, headers=auth_header("fc_bad"))
        assert resp.status_code == 422

    def test_saves(self, client, create_user, auth_header):
        create_user(username="fc_save")
        body = {"no_algorithm": True, "learn_from": ["saved"], "max_in_a_row": 2}
        got = client.put("/profile/me/algo-settings", json=body,
                         headers=auth_header("fc_save")).json()  # fmt: skip
        assert (got["no_algorithm"], got["learn_from"], got["max_in_a_row"]) == (True, ["saved"], 2)


@pytest.fixture()
def learner(create_user, create_post, db_session):
    """Likes: birds x3 (one a year old), jokes x1, tea x2."""
    author, me = create_user(username="lm_author"), create_user(username="lm_me")
    now = int(time.time())
    for topic, n in (("birds", 3), ("jokes", 1), ("tea", 2)):
        for i in range(n):
            post = create_post(user=author, text=f"{topic} {i}", metadata={"tags": [topic]})
            old = topic == "birds" and i == 0
            when = now - 400 * 86_400 if old else now - 60
            db_session.add(PostLike(user_id=me.id, post_id=post.id, created_at=when))
    db_session.commit()
    return me


def _set(db_session, user, **settings):
    user.algo_settings = settings
    db_session.commit()


class TestListModes:
    def test_automatic_by_default_learns_everything(self, learner, db_session):
        assert interests_of(learner, db_session) == {"birds": 1.0, "jokes": 1 / 3, "tea": 2 / 3}

    def test_rules_min_reactions_and_max_topics(self, learner, db_session):
        _set(db_session, learner, topic_min_reactions=2, max_topics=1)
        assert interests_of(learner, db_session) == {"birds": 1.0}

    def test_rules_fade(self, learner, db_session):
        _set(db_session, learner, topic_fade_days=30)
        assert interests_of(learner, db_session) == {"birds": 1.0, "tea": 1.0, "jokes": 0.5}

    def test_manual_uses_nothing_learned(self, learner, db_session):
        _set(db_session, learner, list_mode="manual")
        assert interests_of(learner, db_session) == {}
        assert learned_interests(learner, db_session) == []

    def test_turned_down_topics_never_come_back(self, learner, db_session):
        _set(db_session, learner, less_categories=["birds"], blocked_categories=["tea"])
        assert interests_of(learner, db_session) == {"jokes": 1.0}

    def test_freezing_keeps_the_list_as_it_was(
        self, learner, db_session, client, auth_header, create_user, create_post
    ):
        resp = client.put("/profile/me/algo-settings", json={"list_mode": "frozen"},
                          headers=auth_header("lm_me"))  # fmt: skip
        assert resp.status_code == 200 and resp.json()["list_mode"] == "frozen"
        before = interests_of(learner, db_session)
        # New reactions don't change a frozen list.
        author = create_user(username="lm_new")
        for i in range(5):
            post = create_post(user=author, text=f"cats {i}", metadata={"tags": ["cats"]})
            db_session.add(PostLike(user_id=learner.id, post_id=post.id))
        db_session.commit()
        db_session.refresh(learner)
        assert interests_of(learner, db_session) == before
        listed = learned_interests(learner, db_session)
        assert listed[0]["reason"] == "kept from when you froze your list"
        # Going back to automatic forgets the kept list and learns again.
        client.put("/profile/me/algo-settings", json={"list_mode": "automatic"},
                   headers=auth_header("lm_me"))  # fmt: skip
        db_session.refresh(learner)
        assert "frozen_topics" not in learner.algo_settings
        assert "cats" in interests_of(learner, db_session)

    def test_less_pushes_a_topic_down(
        self, client, create_user, create_post, auth_header, db_session
    ):
        author, me = create_user(username="ls_author"), create_user(username="ls_me")
        now = int(time.time())
        create_post(user=author, text="football post", metadata={"tags": ["football"]},
                    unix_timestamp=now - 60)  # fmt: skip
        create_post(user=author, text="other post", unix_timestamp=now - 120)
        _set(db_session, me, randomness=0)
        assert _feed(client, auth_header, "ls_me")[0] == "football post"
        _set(db_session, me, randomness=0, less_categories=["football"])
        assert _feed(client, auth_header, "ls_me")[0] == "other post"

    @pytest.mark.parametrize(
        "body", [{"list_mode": "sometimes"}, {"topic_min_reactions": 0}, {"max_topics": 500}]
    )
    def test_rules_out_of_range_are_refused(self, client, create_user, auth_header, body):
        create_user(username="lm_bad")
        resp = client.put("/profile/me/algo-settings", json=body, headers=auth_header("lm_bad"))
        assert resp.status_code == 422


@pytest.mark.parametrize(
    ("authors", "most", "want"),
    [
        ("baa", 1, "aba"),
        ("aabbb", 2, "ababb"),
        ("aaab", 2, "aaba"),
        ("aaabb", 1, "ababa"),
        ("aaaab", 1, "abaaa"),
    ],
)
def test_limit_runs_looks_ahead(authors, most, want):
    page = [_p(n, a) for n, a in enumerate(authors)]
    assert "".join(p.user_id for p in limit_runs(page, most)) == want


def test_no_algorithm_still_hides_blocked_topics(
    client, create_user, create_post, auth_header, db_session
):
    friend, me = create_user(username="na_friend"), create_user(username="na_me")
    create_post(user=friend, text="football again", metadata={"tags": ["football"]})
    create_post(user=friend, text="a quiet walk")
    db_session.execute(followers.insert().values(follower_id=me.id, followed_id=friend.id))
    me.algo_settings = {"no_algorithm": True, "blocked_categories": ["football"]}
    db_session.commit()
    assert _feed(client, auth_header, "na_me") == ["a quiet walk"]


class TestSecondReview:
    def test_a_topic_has_one_level(self, client, create_user, auth_header, db_session):
        me = create_user(username="lv_me")
        head = auth_header("lv_me")
        client.put(
            "/profile/me/algo-settings",
            json={"preferred_categories": ["golf", "tea"]},
            headers=head,
        )
        client.put("/profile/me/algo-settings", json={"less_categories": ["golf"]}, headers=head)
        db_session.refresh(me)
        assert me.algo_settings["preferred_categories"] == ["tea"]
        both = {"preferred_categories": ["x"], "blocked_categories": ["x"]}
        assert client.put("/profile/me/algo-settings", json=both, headers=head).status_code == 422

    def test_stored_overlap_reads_as_the_stronger_level(self):
        t = Tailoring.from_settings({"preferred_categories": ["golf"], "less_categories": ["golf"]})
        assert t.preferred == () and t.less == ("golf",)

    def test_pause_covers_a_frozen_list(self, create_user, db_session):
        me = create_user(username="lv_pause")
        me.algo_settings = {"list_mode": "frozen", "frozen_topics": {"golf": 1.0},
                            "learning_paused": True}  # fmt: skip
        db_session.commit()
        assert interests_of(me, db_session) == {}

    def test_freezing_again_without_a_kept_list_keeps_one(
        self, learner, client, auth_header, db_session
    ):
        learner.algo_settings = {"list_mode": "frozen"}  # an earlier save lost the list
        db_session.commit()
        client.put("/profile/me/algo-settings", json={"list_mode": "frozen"},
                   headers=auth_header("lm_me"))  # fmt: skip
        db_session.refresh(learner)
        assert learner.algo_settings["frozen_topics"]

    @pytest.mark.parametrize("value", ["yes", 1, "true"])
    def test_blackpill_opt_in_must_be_a_real_true(self, value, client, create_user, auth_header):
        create_user(username="lv_bp")
        resp = client.put("/profile/me/algo-settings", json={"show_blackpill": value},
                          headers=auth_header("lv_bp"))  # fmt: skip
        assert resp.status_code == 422


def test_freezing_while_paused_keeps_what_was_learned(learner, client, auth_header, db_session):
    learner.algo_settings = {"learning_paused": True}
    db_session.commit()
    client.put(
        "/profile/me/algo-settings", json={"list_mode": "frozen"}, headers=auth_header("lm_me")
    )
    db_session.refresh(learner)
    assert set(learner.algo_settings["frozen_topics"]) == {"birds", "jokes", "tea"}


def test_a_null_setting_changes_nothing(client, create_user, auth_header):
    create_user(username="nul_me")
    head = auth_header("nul_me")
    client.put("/profile/me/algo-settings", json={"max_in_a_row": 2}, headers=head)
    resp = client.put("/profile/me/algo-settings", json={"max_in_a_row": None}, headers=head)
    assert resp.status_code == 200 and resp.json()["max_in_a_row"] == 2
    assert client.get("/profile/me/algo-settings", headers=head).json()["max_in_a_row"] == 2


def test_freezing_while_moving_a_topic_uses_the_new_levels(
    learner, client, auth_header, db_session
):
    learner.algo_settings = {"blocked_categories": ["birds"]}
    db_session.commit()
    body = {"list_mode": "frozen", "preferred_categories": ["birds"]}
    client.put("/profile/me/algo-settings", json=body, headers=auth_header("lm_me"))
    db_session.refresh(learner)
    assert "birds" in learner.algo_settings["frozen_topics"]


def test_an_older_long_list_does_not_block_other_settings(
    client, create_user, auth_header, db_session
):
    me = create_user(username="cap_old")
    old = [f"topic{n}" for n in range(60)]
    me.algo_settings = {"preferred_categories": old}
    db_session.commit()
    head = auth_header("cap_old")
    body = {"preferred_categories": old, "max_in_a_row": 2}
    assert client.put("/profile/me/algo-settings", json=body, headers=head).status_code == 200
    grown = {"preferred_categories": [*old, "new"]}
    assert client.put("/profile/me/algo-settings", json=grown, headers=head).status_code == 422
    fresh = {"preferred_categories": [f"x{n}" for n in range(51)]}
    assert client.put("/profile/me/algo-settings", json=fresh, headers=head).status_code == 422


def test_an_older_overlap_does_not_block_other_settings(
    client, create_user, auth_header, db_session
):
    me = create_user(username="lvl_old")
    me.algo_settings = {"preferred_categories": ["Birds", "tea"], "blocked_categories": ["birds"]}
    db_session.commit()
    head = auth_header("lvl_old")
    body = {"preferred_categories": ["Birds", "tea"], "blocked_categories": ["birds"],
            "max_in_a_row": 2}  # fmt: skip
    resp = client.put("/profile/me/algo-settings", json=body, headers=head)
    assert resp.status_code == 200
    assert resp.json()["preferred_categories"] == ["tea"]  # block wins, as in the ranking
    assert resp.json()["blocked_categories"] == ["birds"]
    new = {"preferred_categories": ["tea", "jazz"], "blocked_categories": ["birds", "jazz"]}
    assert client.put("/profile/me/algo-settings", json=new, headers=head).status_code == 422
