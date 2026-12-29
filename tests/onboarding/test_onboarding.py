"""The sign-up steps: topics, interests, people to follow (app/onboarding)."""

from datetime import date

import pytest

from app.auth.models import followers
from app.blocks.models import Block
from app.onboarding import service

ADULT = date(1990, 5, 5)
MINOR = date(date.today().year - 15, 1, 1)


@pytest.fixture()
def world(create_user, create_post, db_session):
    def person(name, born, topics, n=1, automated=False):
        user = create_user(username=name)
        user.birthdate = born
        user.is_automated = automated
        for i in range(n):
            create_post(user=user, text=f"{name} {i}", metadata={"tags": topics})
        return user

    people = {
        "climber": person("climber", ADULT, ["climbing"], n=3),
        "filmer": person("filmer", ADULT, ["film", "climbing"], n=1),
        "teen_climber": person("teen_climber", MINOR, ["climbing"], n=2),
        "noage": person("noage", None, ["climbing"], n=1),
        "feed": person("climbfeed", ADULT, ["climbing"], n=2, automated=True),
        "adult_me": person("adult_me", ADULT, [], n=0),
        "teen_me": person("teen_me", MINOR, [], n=0),
    }
    db_session.commit()
    return people


def _names(found):
    return [a["username"] for a in found]


def test_clean_picks():
    assert service.clean_picks([" #Climbing", "climbing", "", "Film "]) == ["climbing", "film"]


def test_popular_topics(world, db_session):
    assert service.popular_topics(db_session)[0] == "climbing"


def test_adults_are_suggested_adults_and_unknown_ages(world, db_session):
    found = service.suggestions(world["adult_me"], ["climbing"], db_session)
    assert _names(found) == ["climber", "climbfeed", "filmer", "noage"]
    assert found[0]["reason"] == "posts about climbing"
    assert found[1]["reason"] == "shares about climbing" and found[1]["automated"]


def test_minors_are_suggested_only_minors(world, db_session):
    assert _names(service.suggestions(world["teen_me"], ["climbing"], db_session)) == [
        "teen_climber"
    ]


def test_adults_never_see_minors(world, db_session):
    assert "teen_climber" not in _names(
        service.suggestions(world["adult_me"], ["climbing"], db_session)
    )


def test_leaves_out_followed_blocked_and_blackpill(world, db_session):
    me = world["adult_me"]
    db_session.execute(
        followers.insert().values(follower_id=me.id, followed_id=world["climber"].id)
    )
    db_session.add(Block(blocker_id=world["noage"].id, blocked_id=me.id, created_at=1))
    for post in world["filmer"].posts:
        post.blackpill = "author"
    db_session.commit()
    assert _names(service.suggestions(me, ["climbing"], db_session)) == ["climbfeed"]


def test_no_picks_no_suggestions(world, db_session):
    assert service.suggestions(world["adult_me"], [], db_session) == []


def test_saving_picks_adds_more_topics(world, client, auth_header, db_session):
    me = world["adult_me"]
    me.algo_settings = {"preferred_categories": ["birds"], "blocked_categories": ["film"]}
    db_session.commit()
    body = client.put("/onboarding/interests", json={"picks": ["#Climbing", "film", "birds"]},
                      headers=auth_header("adult_me")).json()  # fmt: skip
    assert body["preferred_categories"] == ["birds", "climbing"]  # a blocked topic stays blocked


def test_endpoints_need_sign_in(client):
    assert client.get("/onboarding/topics").status_code == 401
    assert client.post("/onboarding/suggestions", json={"picks": ["x"]}).status_code == 401


def test_suggestions_endpoint(world, client, auth_header):
    body = client.post("/onboarding/suggestions", json={"picks": ["climbing"]},
                       headers=auth_header("teen_me")).json()  # fmt: skip
    assert _names(body["accounts"]) == ["teen_climber"]


def test_interests_stop_at_the_cap(client, create_user, auth_header, db_session):
    from app.posts.tailoring import MAX_PREFERRED

    me = create_user(username="ob_cap")
    for start in range(0, MAX_PREFERRED + 20, 20):
        picks = [f"topic{n}" for n in range(start, start + 20)]
        client.put("/onboarding/interests", json={"picks": picks}, headers=auth_header("ob_cap"))
    db_session.refresh(me)
    assert len(me.algo_settings["preferred_categories"]) == MAX_PREFERRED


def test_settings_refuse_more_than_the_cap(client, create_user, auth_header):
    create_user(username="ob_cap2")
    body = {"preferred_categories": [f"t{n}" for n in range(51)]}
    resp = client.put("/profile/me/algo-settings", json=body, headers=auth_header("ob_cap2"))
    assert resp.status_code == 422


def test_interests_skip_topics_set_to_less(client, create_user, auth_header, db_session):
    me = create_user(username="ob_less")
    me.algo_settings = {"less_categories": ["golf"]}
    db_session.commit()
    client.put(
        "/onboarding/interests", json={"picks": ["golf", "tea"]}, headers=auth_header("ob_less")
    )
    db_session.refresh(me)
    assert me.algo_settings["preferred_categories"] == ["tea"]


def test_interests_compare_topics_the_same_way(client, create_user, auth_header, db_session):
    me = create_user(username="ob_norm")
    me.algo_settings = {"less_categories": ["Climbing"], "preferred_categories": ["Film"]}
    db_session.commit()
    client.put("/onboarding/interests", json={"picks": ["climbing", "film", "tea"]},
               headers=auth_header("ob_norm"))  # fmt: skip
    db_session.refresh(me)
    assert me.algo_settings["preferred_categories"] == ["Film", "tea"]


def test_suggestions_count_posts_not_topic_matches(create_user, create_post, db_session):
    def person(name, posts):
        user = create_user(username=name)
        user.birthdate = ADULT
        for i, tags in enumerate(posts):
            create_post(user=user, text=f"{name} {i}", metadata={"tags": tags})
        return user

    person("one_post_three_topics", [["climbing", "film", "tea"]])
    person("two_posts", [["climbing"], ["film"]])
    me = person("picker", [])
    db_session.commit()
    found = service.suggestions(me, ["climbing", "film", "tea"], db_session)
    assert _names(found)[:2] == ["two_posts", "one_post_three_topics"]
