"""A reply's intent and source (Thinking-first, Phase 2)."""

import pytest

PARENT_TEXT = "Library open on Sundays?\nWe'd need staff every   Sunday though."


@pytest.fixture()
def thread(create_user, auth_header, create_post):
    ann = create_user(username="ann")
    create_user(username="ben")
    post = create_post(ann, text=PARENT_TEXT)
    return post, auth_header("ben")


def _reply(client, h, parent_id, **extras):
    data = {
        "text": "could just do one sunday a month",
        "is_reply": "true",
        "parent_post_id": str(parent_id),
    }
    return client.post("/posts/add", data={**data, **extras}, headers=h)


def _only_reply(client, parent_id):
    [reply] = client.get(f"/posts/{parent_id}/replies").json()["replies"]
    return reply


def test_a_plain_reply_has_no_extras(client, thread):
    post, h = thread
    assert _reply(client, h, post.id).status_code == 200
    reply = _only_reply(client, post.id)
    assert (reply["reply_intent"], reply["reply_source"]) == (None, None)


def test_a_reply_keeps_its_intent_and_link(client, thread):
    post, h = thread
    url = "https://www.Library.example.org/sunday-hours?pilot=1"
    assert (
        _reply(client, h, post.id, reply_intent="pushing_back", source_url=url).status_code == 200
    )
    reply = _only_reply(client, post.id)
    assert reply["reply_intent"] == "pushing_back"
    assert reply["reply_source"] == {"kind": "link", "url": url, "domain": "library.example.org"}


def test_a_quote_must_be_in_the_post_word_for_word(client, thread):
    post, h = thread
    # Spacing and line breaks don't matter; the words and their case do.
    res = _reply(client, h, post.id, source_quote="  We'd need staff every Sunday though. ")
    assert res.status_code == 200
    assert _only_reply(client, post.id)["reply_source"] == {
        "kind": "quote",
        "text": "We'd need staff every Sunday though.",
    }
    for made_up in ("we'd need staff every sunday though.", "Libraries should close."):
        res = _reply(client, h, post.id, source_quote=made_up)
        assert (res.status_code, res.json()["detail"]) == (400, "that quote isn't in the post")


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "ftp://files.example.org/a",
        "https://trusted.example@evil.example/",
        "https://",
        "https://exa mple.org",
        "https://example.org/\nx",
    ],
)
def test_only_plain_web_links_are_kept(client, thread, url):
    post, h = thread
    res = _reply(client, h, post.id, source_url=url)
    assert (res.status_code, res.json()["detail"]) == (422, "that link doesn't look right")


def test_limits_and_combinations_are_refused(client, thread):
    post, h = thread
    assert _reply(client, h, post.id, reply_intent="dunking").status_code == 422
    assert _reply(client, h, post.id, source_url="https://e.org/" + "a" * 2048).status_code == 422
    assert _reply(client, h, post.id, source_quote="x" * 281).status_code == 422
    both = _reply(client, h, post.id, source_url="https://e.org", source_quote="Sundays")
    assert (both.status_code, both.json()["detail"]) == (400, "pick a link or a quote, not both")
    assert client.get(f"/posts/{post.id}/replies").json()["replies"] == []


def test_only_replies_carry_extras(client, thread):
    _, h = thread
    res = client.post(
        "/posts/add",
        data={"text": "a new post", "reply_intent": "asking", "source_url": "https://e.org"},
        headers=h,
    )
    assert (res.status_code, res.json()["detail"]) == (400, "only replies can have a source or tag")
