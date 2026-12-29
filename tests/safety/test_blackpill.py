"""Blackpill posts: marked, hidden by default, adults may choose to see them."""

from datetime import date

import pytest

from app.safety.blackpill import BlackpillBy, may_see_blackpill

ADULT = date(1990, 1, 1)
MINOR = date(date.today().year - 15, 1, 1)


@pytest.fixture()
def people(create_user, create_post, db_session):
    author = create_user(username="bp_author")
    marked = create_post(user=author, text="nothing will ever change for people like us")
    marked.blackpill = BlackpillBy.AUTHOR.value
    create_post(user=author, text="an ordinary post about the weather")
    adult = create_user(username="bp_adult")
    adult.birthdate = ADULT
    minor = create_user(username="bp_minor")
    minor.birthdate = MINOR
    db_session.commit()
    return author, adult, minor


def _texts(client, path, headers=None, params=None):
    return [p["text"] for p in client.get(path, headers=headers, params=params).json()["posts"]]


class TestWhoMaySee:
    def test_nobody_by_default(self, people):
        _, adult, minor = people
        assert not may_see_blackpill(None)
        assert not may_see_blackpill(adult)
        assert not may_see_blackpill(minor)

    def test_an_adult_who_chose(self, people, client, auth_header):
        resp = client.put("/profile/me/algo-settings", json={"show_blackpill": True},
                          headers=auth_header("bp_adult"))  # fmt: skip
        assert resp.status_code == 200 and resp.json()["show_blackpill"] is True
        assert resp.json()["blackpill_allowed"] is True

    def test_a_minor_cannot_choose(self, people, client, auth_header):
        resp = client.put("/profile/me/algo-settings", json={"show_blackpill": True},
                          headers=auth_header("bp_minor"))  # fmt: skip
        assert resp.status_code == 403
        got = client.get("/profile/me/algo-settings", headers=auth_header("bp_minor")).json()
        assert got["blackpill_allowed"] is False and got["show_blackpill"] is False

    def test_unknown_age_cannot_choose(self, create_user, client, auth_header):
        create_user(username="bp_noage")
        resp = client.put("/profile/me/algo-settings", json={"show_blackpill": True},
                          headers=auth_header("bp_noage"))  # fmt: skip
        assert resp.status_code == 403

    def test_a_stored_choice_never_applies_to_a_minor(self, people, db_session):
        _, _, minor = people
        minor.algo_settings = {"show_blackpill": True}
        db_session.commit()
        assert not may_see_blackpill(minor)


class TestHidden:
    @pytest.mark.parametrize("path", ["/posts/algo", "/posts/", "/posts/trending", "/posts/random"])
    def test_hidden_from_feeds_by_default(self, people, client, auth_header, path):
        assert "nothing will ever change for people like us" not in _texts(
            client, path, auth_header("bp_adult")
        )

    def test_hidden_from_search(self, people, client):
        assert _texts(client, "/posts/search/posts", params={"q": "nothing will ever"}) == []

    def test_shown_to_an_adult_who_chose(self, people, client, auth_header, db_session):
        _, adult, _ = people
        adult.algo_settings = {"show_blackpill": True}
        db_session.commit()
        texts = _texts(client, "/posts/", auth_header("bp_adult"))
        assert "nothing will ever change for people like us" in texts

    def test_a_direct_link_is_unavailable_unless_allowed(
        self, people, client, auth_header, db_session
    ):
        from app.posts.models import PostModel

        post = db_session.query(PostModel).filter(PostModel.blackpill.is_not(None)).one()
        for who in (
            None,
            "bp_minor",
            "bp_adult",
        ):  # signed out, a minor, an adult who didn't choose
            headers = auth_header(who) if who else None
            for path in (f"/posts/{post.id}", f"/posts/{post.id}/why", f"/posts/{post.id}/edits"):
                assert client.get(path, headers=headers).status_code == 404, (who, path)
        mine = client.get(f"/posts/{post.id}", headers=auth_header("bp_author")).json()["post"]
        assert mine["blackpill"] is True  # the author still sees their own, labelled
        _, adult, _ = people
        adult.algo_settings = {"show_blackpill": True}
        db_session.commit()
        chose = client.get(f"/posts/{post.id}", headers=auth_header("bp_adult")).json()["post"]
        assert chose["blackpill"] is True


class TestEveryReaderPath:
    """Replies, saved posts and profiles go through the same check (review, 12-29)."""

    def _marked(self, db_session):
        from app.posts.models import PostModel

        return db_session.query(PostModel).filter(PostModel.blackpill.is_not(None)).one()

    def test_replies(self, people, create_post, client, auth_header, db_session):
        author, _, _ = people
        top = create_post(user=author, text="a plain post")
        reply = self._marked(db_session)
        reply.parent_post_id, reply.is_reply = top.id, True
        db_session.commit()
        for who in (None, "bp_minor", "bp_adult"):
            headers = auth_header(who) if who else None
            replies = client.get(f"/posts/{top.id}/replies", headers=headers).json()["replies"]
            assert replies == [], who

    def test_saved(self, people, client, auth_header, db_session):
        from app.posts.models import PostSave

        _, adult, minor = people
        marked = self._marked(db_session)
        for reader in (adult, minor):
            db_session.add(PostSave(user_id=reader.id, post_id=marked.id))
        db_session.commit()
        for who in ("bp_minor", "bp_adult"):
            saved = client.get("/posts/saved", headers=auth_header(who)).json()
            posts = saved["posts"] if isinstance(saved, dict) else saved
            assert all(p["id"] != marked.id for p in posts), who

    def test_profile(self, people, client, auth_header, db_session):
        marked = self._marked(db_session)
        for who in (None, "bp_minor", "bp_adult"):
            headers = auth_header(who) if who else None
            body = client.get("/profile/bp_author", headers=headers).json()
            assert all(p["id"] != marked.id for p in body.get("posts", [])), who
        own = client.get("/profile/bp_author", headers=auth_header("bp_author")).json()
        assert any(p["id"] == marked.id for p in own["posts"])


def test_the_author_can_mark_their_own_post(client, create_user, auth_header, db_session):
    from app.posts.models import PostModel

    create_user(username="bp_writer")
    resp = client.post("/posts/add", data={"text": "a bleak take", "blackpill": "true"},
                       headers=auth_header("bp_writer"))  # fmt: skip
    assert resp.status_code in (200, 201)
    assert db_session.query(PostModel).one().blackpill == "author"


class TestReviewFixes:
    def test_a_stored_false_string_is_not_a_yes(self, people, db_session):
        _, adult, _ = people
        adult.algo_settings = {"show_blackpill": "false"}
        db_session.commit()
        assert not may_see_blackpill(adult)

    def test_quoting_a_blackpill_post_doesnt_show_it(
        self, people, create_user, create_post, db_session, client, auth_header
    ):
        author, adult, minor = people
        marked = next(p for p in author.posts if p.blackpill)
        quoter = create_user(username="bp_quoter")
        quote = create_post(user=quoter, text="look at this", parent_post_id=marked.id)
        db_session.commit()
        for who in ("bp_minor", "bp_adult", None):
            headers = auth_header(who) if who else None
            got = client.get(f"/posts/{quote.id}", headers=headers).json()["post"]
            assert got["quoted_post"] is None and got["quote_unavailable"] is True, who
        adult.algo_settings = {"show_blackpill": True}
        db_session.commit()
        got = client.get(f"/posts/{quote.id}", headers=auth_header("bp_adult")).json()["post"]
        assert got["quoted_post"]["text"] == marked.text

    def test_marked_after_quoting_hides_too(self, create_user, create_post, db_session, client):
        parent = create_post(user=create_user(username="bp_later"), text="said a thing")
        quote = create_post(user=create_user(username="bp_q2"), text="hm", parent_post_id=parent.id)
        db_session.commit()
        assert client.get(f"/posts/{quote.id}").json()["post"]["quoted_post"] is not None
        parent.blackpill = BlackpillBy.MODERATOR.value
        db_session.commit()
        assert client.get(f"/posts/{quote.id}").json()["post"]["quoted_post"] is None
