"""Direct service-level unit tests for app/follow/service.py.

API-level coverage lives in tests/follow/test_views.py; the unverified-user
gating flow is covered by tests/integration/test_email_verification.py.
"""

import pytest

from app.follow import service


class TestIsFollowing:
    def test_false_when_no_relation(self, db_session, create_user):
        alice = create_user(username="alice_isf")
        bob = create_user(username="bob_isf")
        assert service.is_following(alice.id, bob.id, db_session) is False

    def test_true_after_follow(self, db_session, create_user):
        alice = create_user(username="alice_isf2")
        bob = create_user(username="bob_isf2")
        alice.followed.append(bob)
        db_session.commit()
        assert service.is_following(alice.id, bob.id, db_session) is True

    def test_asymmetric(self, db_session, create_user):
        """Following is directional: A→B does not imply B→A."""
        alice = create_user(username="alice_asym")
        bob = create_user(username="bob_asym")
        alice.followed.append(bob)
        db_session.commit()
        assert service.is_following(alice.id, bob.id, db_session) is True
        assert service.is_following(bob.id, alice.id, db_session) is False


class TestFollowUser:
    def test_persists_edge(self, db_session, create_user):
        alice = create_user(username="alice_fu")
        bob = create_user(username="bob_fu")
        service.follow_user(alice, bob, db_session)
        db_session.refresh(alice)
        assert bob in alice.followed

    def test_appears_in_is_following(self, db_session, create_user):
        alice = create_user(username="alice_appear")
        bob = create_user(username="bob_appear")
        service.follow_user(alice, bob, db_session)
        assert service.is_following(alice.id, bob.id, db_session) is True


class TestUnfollowUser:
    def test_removes_edge(self, db_session, create_user):
        alice = create_user(username="alice_uf")
        bob = create_user(username="bob_uf")
        service.follow_user(alice, bob, db_session)
        service.unfollow_user(alice, bob, db_session)
        db_session.refresh(alice)
        assert bob not in alice.followed
        assert service.is_following(alice.id, bob.id, db_session) is False

    def test_multiple_follows_and_selective_unfollow(self, db_session, create_user):
        alice = create_user(username="alice_multi")
        bob = create_user(username="bob_multi")
        carol = create_user(username="carol_multi")
        service.follow_user(alice, bob, db_session)
        service.follow_user(alice, carol, db_session)
        service.unfollow_user(alice, bob, db_session)
        db_session.refresh(alice)
        assert bob not in alice.followed
        assert carol in alice.followed


class TestListFollowed:
    @pytest.fixture()
    def alice(self, db_session, create_user):
        followed = [create_user(username=n) for n in ("zed", "bob", "Bobby", "b_x", "carol")]
        followed[-1].is_banned = True
        alice = create_user(username="alice")
        alice.followed.extend(followed)
        create_user(username="bea")  # not followed
        db_session.commit()
        return alice

    def _names(self, alice, prefix, db_session):
        users, has_more = service.list_followed(alice, prefix, db_session)
        return [u["username"] for u in users], has_more

    def test_everyone_followed_a_to_z_without_the_banned(self, alice, db_session):
        assert self._names(alice, "", db_session) == (["b_x", "bob", "Bobby", "zed"], False)

    @pytest.mark.parametrize(
        ("prefix", "names"),
        [("bo", ["bob", "Bobby"]), ("BO", ["bob", "Bobby"]), ("b_", ["b_x"]), ("%", []), ("q", [])],
    )
    def test_matches_the_start_of_the_name_literally(self, alice, db_session, prefix, names):
        assert self._names(alice, prefix, db_session) == (names, False)

    def test_says_when_there_are_more(self, db_session, create_user, monkeypatch):
        monkeypatch.setattr(service, "FOLLOWING_PAGE_LIMIT", 2)
        followed = [create_user(username=f"u{i}") for i in range(3)]
        alice = create_user(username="alice")
        alice.followed.extend(followed)
        db_session.commit()
        assert self._names(alice, "", db_session) == (["u0", "u1"], True)
