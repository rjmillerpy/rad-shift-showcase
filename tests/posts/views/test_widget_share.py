"""Widgets shared in posts: a store widget, played inside the post."""

import pytest

from app.widgets.models import Widget


@pytest.fixture
def make_widget(db_session):
    def _make(author, status="approved"):
        widget = Widget(
            author_id=author.id,
            title="Tidepool",
            category="game",
            language="html",
            code="<p>hi</p>",
            status=status,
            icon_emoji="🐚",
            default_width=480,
            default_height=360,
            created_at=1,
        )
        db_session.add(widget)
        db_session.commit()
        return widget

    return _make


def _share(client, headers, widget_id):
    return client.post(
        "/posts/add", data={"text": "Try this", "widget_id": str(widget_id)}, headers=headers
    )


def test_a_store_widget_plays_in_the_post_and_counts_the_share(
    client, create_user, auth_header, make_widget, db_session
):
    author = create_user(username="sharer")
    widget = make_widget(author)
    assert _share(client, auth_header("sharer"), widget.id).status_code == 200

    (post,) = client.get("/posts/").json()["posts"]
    assert post["widget"] == {
        "id": widget.id,
        "title": "Tidepool",
        "icon_emoji": "🐚",
        "width": 480,
        "height": 360,
    }
    db_session.refresh(widget)
    assert widget.shares == 1


@pytest.mark.parametrize("status", ["draft", "submitted", "rejected", "suspended"])
def test_a_widget_not_in_the_store_cant_be_shared(
    client, create_user, auth_header, make_widget, status
):
    author = create_user(username="sharer")
    widget = make_widget(author, status=status)
    resp = _share(client, auth_header("sharer"), widget.id)
    assert resp.status_code == 400
    assert "isn't in the store" in resp.json()["detail"]
    assert client.get("/posts/").json()["posts"] == []


def test_an_unknown_widget_cant_be_shared(client, create_user, auth_header):
    create_user(username="sharer")
    assert _share(client, auth_header("sharer"), 987654).status_code == 400


def test_a_post_without_a_widget_has_none(client, create_user, auth_header):
    create_user(username="plain")
    client.post("/posts/add", data={"text": "no widget"}, headers=auth_header("plain"))
    assert client.get("/posts/").json()["posts"][0]["widget"] is None


def test_the_embed_goes_when_the_widget_leaves_the_store(
    client, create_user, auth_header, make_widget, db_session
):
    author = create_user(username="sharer")
    widget = make_widget(author)
    _share(client, auth_header("sharer"), widget.id)
    widget.status = "suspended"
    db_session.commit()
    (post,) = client.get("/posts/").json()["posts"]
    assert post["widget"] is None
    assert post["text"] == "Try this"
