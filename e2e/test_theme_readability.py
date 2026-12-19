"""No page goes blank in any colour theme.

The older pages set their own light backgrounds or dark text. In a theme of
the opposite kind their text can end up the same colour as what is behind it:
post text was once white on white, and axe files an exact match under "needs
review" instead of failing it. So the text is measured on rendered pixels.

The floor here means "a person can see it at all". Pages reach the full 4.5:1
as each is redesigned; the design system itself is held to it in
test_softtouch.py.
"""

import uuid

import httpx
import pytest
from playwright.sync_api import Page

from e2e.helpers import latest_post_id
from e2e.softtouch_checks import THEMES, measure_text

VISIBLE = 2.5

PAGES = (
    "/lame",
    "/post/{post}",
    "/agora/{post}",
    "/profile",
    "/profile/{username}",
    "/profile/customize",
    "/blog",
    "/blog/new",
    "/messages",
    "/groups",
    "/notes",
    "/notifications",
    "/settings/agora",
    "/settings/blocked",
    "/settings/bubbles",
    "/settings/chronicle",
)


@pytest.mark.parametrize("theme", THEMES)
def test_text_is_visible_on_every_page(
    page: Page, api: httpx.Client, verified_user: dict, theme: str
) -> None:
    headers = {"Authorization": f"Bearer {verified_user['access_token']}"}
    text = f"Readable {uuid.uuid4().hex[:6]}. The harbour reopens at noon."
    api.post("/posts/add", data={"text": text}, headers=headers).raise_for_status()
    name = verified_user["username"]
    post = latest_post_id(name)
    look = {"material": "leather", "theme": theme}
    api.put("/profile/me/appearance-settings", json=look, headers=headers).raise_for_status()

    page.goto("/login")
    page.evaluate("t => localStorage.setItem('token', t)", verified_user["access_token"])
    faint = []
    for route in PAGES:
        path = route.format(post=post, username=name)
        page.goto(path)
        page.wait_for_load_state("networkidle")
        page.wait_for_selector(f"html[data-theme={theme}][data-material=leather]")
        measured = measure_text(page)
        assert measured, f"{path} shows no text at all"
        faint += [f"{path} {t.text!r} {t.ratio:.2f}" for t in measured if t.ratio < VISIBLE]
    assert not faint, "\n".join(faint)
