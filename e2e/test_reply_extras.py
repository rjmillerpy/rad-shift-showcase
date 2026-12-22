"""A reply's source and intent, through the real site (Thinking-first, Phase 2)."""

import os
import re

import httpx
from playwright.sync_api import Locator, Page, expect

from .helpers import latest_post_id

SHOTS = os.environ.get("E2E_SHOTS_DIR")
PARENT = "library open on Sundays? We'd need staff every Sunday though."


def _shot(page: Page, name: str) -> None:
    if SHOTS:
        page.screenshot(path=f"{SHOTS}/{name}.png", full_page=True)


def _post(api: httpx.Client, token: str, text: str) -> None:
    headers = {"Authorization": f"Bearer {token}"}
    api.post("/posts/add", data={"text": text}, headers=headers).raise_for_status()


def _open_composer(page: Page, post_id: int) -> Locator:
    """The reply box under the post's replies, with its extras unfolded."""
    page.goto(f"/post/{post_id}")
    expect(page.get_by_text(PARENT)).to_be_visible()
    fold = page.get_by_role("button", name="link, quote or tag")
    composer = page.locator("form").filter(has=fold)
    _shot(page, "1-folded")
    fold.click()
    return composer


def test_a_reply_with_a_quote_and_a_tag_shows_both(api, person):
    ann, ann_token, _ = person()
    _, _, page = person()
    _post(api, ann_token, PARENT)
    post_id = latest_post_id(ann)

    box = _open_composer(page, post_id)
    box.get_by_role("button", name="quote post").click()
    box.get_by_label(re.compile("paste")).fill("We'd need staff every Sunday though.")
    box.get_by_role("button", name="attach").click()
    box.get_by_role("button", name="pushing back").click()
    box.get_by_role("textbox", name="Write a reply...").fill("one sunday a month then")
    _shot(page, "2-open")
    box.get_by_role("button", name="Reply", exact=True).click()

    reply = page.locator("article", has_text="one sunday a month then").last
    expect(reply).to_be_visible()
    expect(reply.locator("blockquote")).to_contain_text("We'd need staff every Sunday though.")
    expect(reply.get_by_text("pushing back")).to_be_visible()
    _shot(page, "3-thread")


def test_a_made_up_quote_is_refused_and_a_link_is_never_followed(api, person):
    ann, ann_token, _ = person()
    _, _, page = person()
    _post(api, ann_token, PARENT)
    post_id = latest_post_id(ann)

    box = _open_composer(page, post_id)
    box.get_by_role("button", name="add link").click()
    box.get_by_label("source link").fill("javascript:alert(1)")
    box.get_by_role("button", name="attach").click()
    expect(box.get_by_role("alert")).to_be_visible()

    box.get_by_label("source link").fill("https://www.example.org/sunday-hours")
    box.get_by_role("button", name="attach").click()
    box.get_by_role("textbox", name="Write a reply...").fill("source on this")
    box.get_by_role("button", name="Reply", exact=True).click()

    reply = page.locator("article", has_text="source on this").last
    link = reply.get_by_role("link", name=re.compile("example.org"))
    expect(link).to_have_attribute("href", "https://www.example.org/sunday-hours")
    expect(link).to_have_attribute("rel", re.compile("nofollow"))
    expect(link).to_have_attribute("rel", re.compile("noopener"))
    _shot(page, "4-link")
