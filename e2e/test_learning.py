"""Phase 3, learning, in a real browser: a post saved as a question comes back
in the feed once it's due, is answered, and shows in Saved as coming back."""

import time

import psycopg2
from playwright.sync_api import Page, expect

from e2e.helpers import DB_DSN, latest_post_id

QUESTION = "why did they dig up the parking lot?"
POST_TEXT = "They dug up the old parking lot because a stream runs under it."


def _make_due(username: str) -> None:
    """Skip the two-day wait: the reader's card is due now."""
    conn = psycopg2.connect(DB_DSN)
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE recall_cards SET due_at = %s FROM users u"
                " WHERE recall_cards.user_id = u.id AND u.username = %s",
                (int(time.time()) - 60, username),
            )
    finally:
        conn.close()


def _save_as_question(page: Page, post_id: int) -> None:
    page.goto(f"/agora/{post_id}")
    page.get_by_role("button", name="save", exact=True).first.click()
    page.get_by_role("button", name="bring it back as a question").click()
    page.get_by_label("your question (optional)").fill(QUESTION)
    is_card = lambda r: r.url.endswith("/learning/cards") and r.request.method == "POST"  # noqa: E731
    with page.expect_response(is_card) as saved:
        page.get_by_role("button", name="save", exact=True).last.click()
    assert saved.value.ok


def test_a_saved_question_comes_back_and_is_answered(person, api):
    author, author_token, _ = person()
    api.post("/posts/add", data={"text": POST_TEXT},
             headers={"Authorization": f"Bearer {author_token}"}).raise_for_status()  # fmt: skip
    post_id = latest_post_id(author)
    reader, _, page = person()

    _save_as_question(page, post_id)
    _make_due(reader)

    page.goto("/newspaper")
    card = page.get_by_role("article", name="remember this?")
    expect(card.get_by_text(QUESTION)).to_be_visible()
    card.get_by_role("button", name="show me").click()
    expect(card.get_by_text(POST_TEXT)).to_be_visible()
    card.get_by_role("button", name="remembered").click()
    expect(card).to_have_count(0)

    page.reload()
    expect(page.get_by_role("article", name="remember this?")).to_have_count(0)

    page.goto("/saved")
    expect(page.get_by_text(POST_TEXT)).to_be_visible()
    expect(page.get_by_role("button", name="bring this back later").first).to_have_attribute(
        "aria-pressed", "true"
    )


CALL = "the footbridge reopens by spring"


def _make_calls_due(username: str) -> None:
    conn = psycopg2.connect(DB_DSN)
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE learning_calls SET due_at = %s FROM users u"
                " WHERE learning_calls.user_id = u.id AND u.username = %s",
                (int(time.time()) - 60, username),
            )
    finally:
        conn.close()


def test_a_call_about_a_post_comes_due_and_is_settled(person, api):
    author, author_token, _ = person()
    api.post("/posts/add", data={"text": POST_TEXT},
             headers={"Authorization": f"Bearer {author_token}"}).raise_for_status()  # fmt: skip
    post_id = latest_post_id(author)
    reader, _, page = person()

    page.goto(f"/calls?post={post_id}")
    expect(page.get_by_text(POST_TEXT)).to_be_visible()
    page.get_by_label("what’s your call?").fill(CALL)
    page.get_by_label("bring it back").fill(
        time.strftime("%Y-%m-%d", time.localtime(time.time() + 3 * 86400))
    )
    page.get_by_role("button", name="pretty sure").click()
    is_call = lambda r: r.url.endswith("/learning/calls") and r.request.method == "POST"  # noqa: E731
    with page.expect_response(is_call) as made:
        page.get_by_role("button", name="save my call").click()
    assert made.value.ok

    _make_calls_due(reader)
    page.reload()
    expect(page.get_by_text("how’d it go?")).to_be_visible()
    page.get_by_role("button", name="it happened").click()
    expect(page.get_by_text("how’d it go?")).to_have_count(0)

    page.goto("/looking-back")
    expect(page.get_by_text(CALL)).to_be_visible()


def test_reading_a_post_together_opens_a_small_club_beside_it(person, api):
    author, author_token, _ = person()
    api.post("/posts/add", data={"text": POST_TEXT},
             headers={"Authorization": f"Bearer {author_token}"}).raise_for_status()  # fmt: skip
    post_id = latest_post_id(author)
    _, _, page = person()

    page.goto(f"/agora/{post_id}")
    page.get_by_role("button", name="more").first.click()
    page.get_by_role("button", name="read with a few people").click()
    page.wait_for_url("**/groups/*")
    expect(page.get_by_role("heading", name="reading together")).to_be_visible()
    expect(page.get_by_text(POST_TEXT)).to_be_visible()

    chat_url = page.url
    page.goto(f"/agora/{post_id}")
    page.get_by_role("button", name="more").first.click()
    page.get_by_role("button", name="read with a few people").click()
    page.wait_for_url(chat_url)  # the same club, not a second one
