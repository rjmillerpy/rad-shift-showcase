"""Changing and deleting your own posts, in a real browser against the real database."""

import re

import httpx
from playwright.sync_api import Page, expect

from e2e.helpers import latest_post_id


def _sign_in(page: Page, api: httpx.Client, user: dict) -> dict[str, str]:
    login = {"username": user["username"], "password": user["password"]}
    token = api.post("/auth/login", json=login).json()["access_token"]
    api.cookies.clear()
    page.goto("/rules")
    page.evaluate("t => localStorage.setItem('token', t)", token)
    return {"Authorization": f"Bearer {token}"}


def _post(api: httpx.Client, user: dict, headers: dict[str, str], text: str) -> int:
    api.post("/posts/add", data={"text": text}, headers=headers).raise_for_status()
    return latest_post_id(user["username"])


def test_editing_a_post_keeps_the_earlier_version(
    page: Page, api: httpx.Client, verified_user: dict
) -> None:
    headers = _sign_in(page, api, verified_user)
    post_id = _post(api, verified_user, headers, "I like tee")
    page.goto(f"/post/{post_id}")
    page.get_by_role("button", name="Edit", exact=True).click()
    field = page.get_by_role("textbox", name="Edit post")
    expect(field).to_be_focused()
    field.fill("never mind")
    field.press("Escape")
    expect(page.get_by_text("I like tee")).to_be_visible()

    page.get_by_role("button", name="Edit", exact=True).click()
    field.fill("I like tea")
    page.get_by_role("button", name="Save changes").click()
    expect(page.get_by_text("I like tea")).to_be_visible()
    page.reload()
    expect(page.get_by_text("I like tea")).to_be_visible()
    page.get_by_role("button", name=re.compile("Edited")).click()
    expect(page.get_by_text("I like tee")).to_be_visible()


def test_deleting_a_post_asks_first_and_leaves_its_quote_standing(
    page: Page, api: httpx.Client, verified_user: dict
) -> None:
    headers = _sign_in(page, api, verified_user)
    post_id = _post(api, verified_user, headers, "Soon gone")
    data = {"text": "Look at this one", "parent_post_id": str(post_id)}
    api.post("/posts/add", data=data, headers=headers).raise_for_status()
    quote_id = latest_post_id(verified_user["username"])

    page.goto(f"/post/{post_id}")
    page.get_by_role("button", name="Delete", exact=True).click()
    page.get_by_role("button", name="Cancel", exact=True).click()
    assert api.get(f"/posts/{post_id}").status_code == 200
    page.get_by_role("button", name="Delete", exact=True).click()
    page.get_by_role("button", name="Delete post").click()
    expect(page).not_to_have_url(re.compile(f"/post/{post_id}"))
    assert api.get(f"/posts/{post_id}").status_code == 404

    page.goto(f"/post/{quote_id}")
    expect(page.get_by_text("Look at this one")).to_be_visible()
    expect(page.get_by_text("This post isn't available")).to_be_visible()
    expect(page.get_by_text("Soon gone")).to_have_count(0)


def test_editing_and_deleting_a_blog_post(
    page: Page, api: httpx.Client, verified_user: dict
) -> None:
    headers = _sign_in(page, api, verified_user)
    title = f"Harbour {verified_user['username']}"
    body = {"title": title, "content_html": "<p>Boats.</p>", "is_draft": False}
    made = api.post("/blog/create", json=body, headers=headers)
    made.raise_for_status()
    slug = made.json()["blog_post"]["slug"]

    page.goto(f"/blog/{slug}")
    page.get_by_role("link", name="Edit", exact=True).click()
    page.get_by_test_id("blog-content").fill("<p>Boats and gulls.</p>")
    page.get_by_role("button", name="Save changes").click()
    expect(page).to_have_url(re.compile(f"/blog/{slug}$"))
    expect(page.get_by_text("Boats and gulls.")).to_be_visible()
    page.get_by_role("button", name="Delete", exact=True).click()
    page.get_by_role("button", name="Delete blog post").click()
    expect(page).to_have_url(re.compile("/blog$"))
    assert api.get(f"/blog/slug/{slug}").status_code == 404
