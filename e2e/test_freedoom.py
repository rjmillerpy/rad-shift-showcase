"""Freedoom in the store, in a real browser, against the full stack.

It waits for an admin's review (the scanner can't read WebAssembly), so the
test approves it, as an admin would, then plays it from the store page: the
sandboxed frame fetches the engine and the 29 MB game file from the API,
compiles the engine and draws the title screen. Then it goes back for review.
"""

import re

import httpx
import pytest
from playwright.sync_api import Page, expect

from e2e.helpers import set_widget_status, widget_id_titled

DRAWN_TIMEOUT_MS = 60_000


@pytest.fixture
def freedoom_id():
    widget_id = widget_id_titled("Freedoom")
    set_widget_status(widget_id, "approved")
    yield widget_id
    set_widget_status(widget_id, "submitted")


def test_freedoom_waits_for_review_until_an_admin_approves_it(api: httpx.Client):
    widget_id = widget_id_titled("Freedoom")
    assert api.get(f"/widgets/{widget_id}/render").status_code == 404
    listed = api.get("/widgets", params={"limit": 100}).json()["widgets"]
    assert "Freedoom" not in {w["title"] for w in listed}


def test_freedoom_loads_and_draws_in_the_stores_sandbox(page: Page, freedoom_id: int):
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(f"/widgets/{freedoom_id}")
    game = page.frame_locator('iframe[title="Freedoom"]')
    game.get_by_role("button", name="Play Freedoom").click()
    expect(game.get_by_role("status")).to_have_text("", timeout=DRAWN_TIMEOUT_MS)
    frame = next(f for f in page.frames if re.search(r"/widgets/\d+/render", f.url))
    lit = frame.evaluate(
        """() => {
          const c = document.getElementById("screen");
          const px = c.getContext("2d").getImageData(0, 0, c.width, c.height).data;
          let lit = 0;
          for (let i = 0; i < px.length; i += 4) if (px[i] + px[i + 1] + px[i + 2] > 60) lit++;
          return lit;
        }"""
    )
    assert lit > 10_000, "the game drew nothing"
    assert errors == []
