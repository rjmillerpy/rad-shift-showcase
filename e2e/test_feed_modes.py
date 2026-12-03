"""Feed modes on the feed-mode framework, in a real browser against the full stack.

Newspaper is the first mode built on ModeShell + useFeed (frontend
src/components/feedMode/); Mosaic was moved onto it. Nothing is mocked.
"""

import uuid

import httpx
from playwright.sync_api import Page, expect


def _sign_in(page: Page, token: str) -> None:
    page.goto("/")
    page.evaluate("token => localStorage.setItem('token', token)", token)


def _post(api: httpx.Client, token: str, text: str) -> None:
    headers = {"Authorization": f"Bearer {token}"}
    api.post("/posts/add", data={"text": text}, headers=headers).raise_for_status()


def test_newspaper_prints_a_new_post_as_a_story(
    page: Page, api: httpx.Client, verified_user: dict
) -> None:
    headline = f"Harbour reopens {uuid.uuid4().hex[:6]}."
    _post(api, verified_user["access_token"], f"{headline} Boats are back by noon.")

    _sign_in(page, verified_user["access_token"])
    page.goto("/newspaper")
    expect(page.get_by_text("The Daily Shift")).to_be_visible()
    story = page.get_by_role("article").filter(has=page.get_by_role("heading", name=headline))
    expect(story).to_be_visible()
    expect(story.get_by_text("Boats are back by noon.")).to_be_visible()
    expect(story.get_by_role("link", name=f"@{verified_user['username']}")).to_be_visible()


def test_newspaper_fits_a_phone_screen(page: Page, api: httpx.Client, verified_user: dict) -> None:
    _post(api, verified_user["access_token"], f"Phone check {uuid.uuid4().hex[:6]}.")
    page.set_viewport_size({"width": 375, "height": 800})
    _sign_in(page, verified_user["access_token"])
    page.goto("/newspaper")
    expect(page.get_by_test_id("front-page")).to_be_visible()
    overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
    assert overflow <= 0, f"the page scrolls sideways by {overflow}px"


def test_the_home_page_offers_newspaper(page: Page) -> None:
    page.goto("/")
    expect(page.get_by_text("Newspaper")).to_be_visible()


def test_a_warned_post_shows_only_its_warning_in_agora(
    page: Page, api: httpx.Client, verified_user: dict
) -> None:
    """Content warnings hold in a mode that lists posts by hand (Phase 5 safety audit)."""
    hidden = f"Hidden words {uuid.uuid4().hex[:6]}"
    headers = {"Authorization": f"Bearer {verified_user['access_token']}"}
    api.post(
        "/posts/add", data={"text": hidden, "content_warning": "spiders"}, headers=headers
    ).raise_for_status()

    _sign_in(page, verified_user["access_token"])
    page.goto("/agora")
    expect(page.get_by_text("Content warning: spiders").first).to_be_visible()
    expect(page.get_by_text(hidden)).to_have_count(0)
