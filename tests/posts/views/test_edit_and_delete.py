"""Authors editing and deleting their own posts."""

import pytest

from app.posts.models import PostTopic


@pytest.fixture()
def ann(create_user, create_post, auth_header):
    user = create_user(username="ann")
    return user, create_post(user=user, text="first #tea"), auth_header("ann")


@pytest.fixture()
def bob(create_user, auth_header):
    return create_user(username="bob"), auth_header("bob")


def _edit(client, post_id, text, headers):
    return client.put(f"/posts/{post_id}", json={"text": text}, headers=headers)


class TestEditing:
    def test_changes_the_text_and_keeps_the_earlier_one(self, client, ann):
        _, post, headers = ann
        assert _edit(client, post.id, " second #coffee ", headers).status_code == 200
        assert _edit(client, post.id, "third", headers).status_code == 200
        shown = client.get(f"/posts/{post.id}").json()["post"]
        assert shown["text"] == "third"
        assert shown["edited_at"]
        versions = client.get(f"/posts/{post.id}/edits").json()["versions"]
        assert [v["text"] for v in versions] == ["second #coffee", "first #tea"]

    def test_topics_follow_the_text(self, client, ann, db_session):
        _, post, headers = ann
        _edit(client, post.id, "now #coffee", headers)
        rows = db_session.query(PostTopic.topic).filter_by(post_id=post.id)
        assert [topic for (topic,) in rows] == ["coffee"]

    def test_saving_the_same_text_is_not_an_edit(self, client, ann):
        _, post, headers = ann
        assert _edit(client, post.id, "first #tea", headers).json()["edited_at"] is None
        assert client.get(f"/posts/{post.id}/edits").json() == {"versions": []}

    def test_a_draft_keeps_no_history(self, client, ann, create_post, db_session):
        user, _, headers = ann
        draft = create_post(user=user, text="rough")
        draft.is_draft = True
        db_session.commit()
        assert _edit(client, draft.id, "better", headers).json()["edited_at"] is None
        assert client.get(f"/posts/{draft.id}/edits").status_code == 404

    def test_refusals(self, client, ann, bob, monkeypatch):
        _, post, headers = ann
        assert _edit(client, post.id, "mine now", bob[1]).status_code == 404
        assert _edit(client, post.id, "x", None).status_code == 401
        assert _edit(client, post.id, "   ", headers).status_code == 400
        assert _edit(client, post.id, "x" * 5001, headers).status_code == 422
        monkeypatch.setattr("app.posts.changes.MAX_EDITS", 0)
        assert _edit(client, post.id, "once more", headers).status_code == 400


class TestDeleting:
    def test_it_disappears_for_everyone(self, client, ann, bob):
        _, post, headers = ann
        client.post(f"/posts/save/{post.id}", headers=bob[1])
        assert client.delete(f"/posts/{post.id}", headers=headers).json() == {
            "status": "deleted",
            "post_id": post.id,
        }
        for who in (headers, bob[1], None):
            assert client.get(f"/posts/{post.id}", headers=who).status_code == 404
        assert client.get("/posts/saved", headers=bob[1]).json()["posts"] == []
        assert client.get(f"/posts/{post.id}/edits").status_code == 404
        assert client.delete(f"/posts/{post.id}", headers=headers).status_code == 404

    def test_only_by_its_author(self, client, ann, bob):
        _, post, _ = ann
        assert client.delete(f"/posts/{post.id}", headers=bob[1]).status_code == 404
        assert client.delete(f"/posts/{post.id}").status_code == 401
        assert client.get(f"/posts/{post.id}").status_code == 200

    @pytest.mark.parametrize("column", ["deleted_at", "removed_at"])
    def test_a_quote_stops_showing_it(self, client, ann, bob, create_post, db_session, column):
        _, post, _ = ann
        quote = create_post(user=bob[0], text="look at this")
        quote.parent_post_id = post.id
        db_session.commit()
        before = client.get(f"/posts/{quote.id}").json()["post"]
        assert before["quoted_post"]["text"] == "first #tea"
        assert before["quote_unavailable"] is False
        setattr(post, column, 1)
        db_session.commit()
        db_session.expire_all()
        after = client.get(f"/posts/{quote.id}").json()["post"]
        assert after["quoted_post"] is None
        assert after["quote_unavailable"] is True
