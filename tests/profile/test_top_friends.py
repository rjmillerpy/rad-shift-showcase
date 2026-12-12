"""Top Friends (app/profile/top_friends.py): only people you follow, in your order."""

import pytest

from app.profile.constants import MAX_TOP_FRIENDS
from app.profile.top_friends import TopFriendsError, set_top_friends, top_friends_of


@pytest.fixture()
def people(create_user, db_session):
    """alice follows bob, carol and dave; erin is a stranger."""
    alice, bob, carol, dave, erin = (
        create_user(username=name) for name in ("alice", "bob", "carol", "dave", "erin")
    )
    alice.followed.extend([bob, carol, dave])
    db_session.commit()
    return alice, bob, carol, dave, erin


def _names(friends):
    return [friend["username"] for friend in friends]


def test_saves_in_the_chosen_order(people, db_session):
    alice = people[0]
    assert _names(set_top_friends(alice, ["dave", "bob"], db_session)) == ["dave", "bob"]
    assert _names(top_friends_of(alice, db_session)) == ["dave", "bob"]


def test_an_empty_list_clears_them(people, db_session):
    alice = people[0]
    set_top_friends(alice, ["bob"], db_session)
    assert set_top_friends(alice, [], db_session) == []


def test_carries_each_friends_picture(people, db_session):
    alice, bob = people[:2]
    bob.profile_picture_url = "https://bucket.example/bob.jpg"
    db_session.commit()
    (friend,) = set_top_friends(alice, ["bob"], db_session)
    assert friend == {
        "username": "bob",
        "profile_picture_url": "https://bucket.example/bob.jpg",
        "streak_days": 0,
        "streak_at_risk": False,
    }


@pytest.mark.parametrize(
    ("usernames", "message"),
    [
        (["erin"], "people you follow: erin"),  # a stranger
        (["bob", "nobody"], "people you follow: nobody"),  # no such user
        (["bob", "bob"], "only be listed once"),
        (["alice"], "your own Top Friend"),
    ],
)
def test_refuses_anyone_you_dont_follow(people, db_session, usernames, message):
    alice = people[0]
    with pytest.raises(TopFriendsError, match=message):
        set_top_friends(alice, usernames, db_session)
    assert alice.top_friend_ids is None  # nothing saved


def test_unfollowing_takes_them_off(people, db_session):
    alice, bob = people[:2]
    set_top_friends(alice, ["bob", "carol"], db_session)
    alice.followed.remove(bob)
    db_session.commit()
    assert _names(top_friends_of(alice, db_session)) == ["carol"]


def test_a_banned_friend_is_hidden_and_cant_be_added(people, db_session):
    alice, bob = people[:2]
    set_top_friends(alice, ["bob", "carol"], db_session)
    bob.is_banned = True
    db_session.commit()
    assert _names(top_friends_of(alice, db_session)) == ["carol"]
    with pytest.raises(TopFriendsError, match="bob"):
        set_top_friends(alice, ["bob"], db_session)


def test_ignores_junk_and_extras_in_the_stored_list(people, db_session):
    alice, bob = people[:2]
    alice.top_friend_ids = ["bob", None, bob.id, *range(10_000, 10_000 + MAX_TOP_FRIENDS)]
    db_session.commit()
    assert _names(top_friends_of(alice, db_session)) == ["bob"]


def test_nobody_listed(people, db_session):
    assert top_friends_of(people[0], db_session) == []
