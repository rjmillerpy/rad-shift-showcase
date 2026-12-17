"""Two people in two browsers: encrypted messages, live updates, the bell and blocking.

Covers what unit tests fake: real WebCrypto keys in IndexedDB, the WebSocket
behind CORS, and Postgres LISTEN/NOTIFY carrying events between them.
"""

import uuid
from collections.abc import Callable

import httpx
import psycopg2
from playwright.sync_api import Page, expect

from e2e.helpers import DB_DSN

LIVE_TIMEOUT_MS = 10_000


def _set_up_messages(page: Page) -> None:
    page.goto("/messages")
    page.get_by_role("button", name="Set up this browser").click()
    expect(page.get_by_role("tab", name="Chats")).to_be_visible()


def _send(page: Page, to: str, text: str) -> None:
    page.get_by_label(f"Message {to}").fill(text)
    page.get_by_role("button", name="Send", exact=True).click()
    expect(page.get_by_text(text, exact=True)).to_be_visible()


def _stored_messages() -> str:
    """Every stored message row as one string, as someone reading the database would see it."""
    with psycopg2.connect(DB_DSN) as conn, conn.cursor() as cur:
        cur.execute("SELECT coalesce(string_agg(m::text, ' '), '') FROM dm_messages m")
        row = cur.fetchone()
    conn.close()
    assert row
    return row[0]


def test_messages_arrive_live_and_blocking_ends_them(
    api: httpx.Client, person: Callable[[], tuple[str, str, Page]]
) -> None:
    ann, ann_token, ann_page = person()
    ben, _, ben_page = person()
    _set_up_messages(ann_page)
    _set_up_messages(ben_page)

    # Ann writes first: it reaches Ben's open page, without a reload, as a request.
    ann_page.goto(f"/messages?to={ben}")
    secret = f"meet at the pier {uuid.uuid4().hex[:8]}"
    _send(ann_page, ben, secret)
    requests = ben_page.get_by_role("tab", name="Requests (1)")
    expect(requests).to_be_visible(timeout=LIVE_TIMEOUT_MS)
    requests.click()
    ben_page.get_by_role("button", name=ann).click()
    expect(ben_page.get_by_text(secret, exact=True)).to_be_visible()
    stored = _stored_messages()
    assert stored and secret not in stored, "the server holds the message in the clear"

    # Ben accepts and answers; the answer appears on Ann's open page.
    ben_page.get_by_role("button", name="Accept").click()
    expect(ben_page.get_by_role("button", name="Accept")).to_have_count(0)
    reply = f"bring snacks {uuid.uuid4().hex[:8]}"
    _send(ben_page, ann, reply)
    expect(ann_page.get_by_text(reply, exact=True)).to_be_visible(timeout=LIVE_TIMEOUT_MS)

    # The bell already counts the request. Ann follows Ben: it goes up without a reload.
    as_ann = {"Authorization": f"Bearer {ann_token}"}
    expect(ben_page.get_by_role("link", name="Notifications, 1 unread")).to_be_visible()
    api.post(f"/follow/{ben}", headers=as_ann).raise_for_status()
    bell = ben_page.get_by_role("link", name="Notifications, 2 unread")
    expect(bell).to_be_visible(timeout=LIVE_TIMEOUT_MS)
    bell.click()
    expect(ben_page.get_by_text(ann).first).to_be_visible()

    # Ben blocks Ann: she can't write to him any more.
    ben_page.goto(f"/profile/{ann}")
    ben_page.get_by_role("button", name="Block", exact=True).click()
    ben_page.get_by_role("button", name="Yes, block").click()
    expect(ben_page.get_by_text(f"You blocked {ann}.")).to_be_visible()
    ann_page.get_by_label(f"Message {ben}").fill("still there?")
    ann_page.get_by_role("button", name="Send", exact=True).click()
    expect(ann_page.get_by_role("main").get_by_role("alert")).to_be_visible()
    expect(ann_page.get_by_role("listitem").filter(has_text="still there?")).to_have_count(0)
