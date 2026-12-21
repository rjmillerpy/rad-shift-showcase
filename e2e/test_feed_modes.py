"""Feed modes on the feed-mode framework, in a real browser against the full stack.

Newspaper is the first mode built on ModeShell + useFeed (frontend
src/components/feedMode/); Mosaic was moved onto it. Nothing is mocked.
"""

import re
import uuid

import httpx
import pytest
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


# Each mode's own piece of page, to know it drew the feed (not just its frame).
MODE_MARKS = {
    "zine": "zine-pages",
    "deck": "deck-card",
    "tarot": "tarot-spread",
    "astrology": "sign-Aries",
    "radio": "now-playing",
    "window-shopping": "shop-street",
    "conspiracy": "cork-board",
    "garden": "garden-bed",
    "dungeon": "dungeon-depth",
    "detective": "case-file",
}
# Marks a mode may show instead, depending on what else is in the shared test database.
MODE_MARK_ALTERNATIVES = {
    "astrology": "my-reading",  # the reader's own sign may be shown first
    "detective": "no-case",  # a case needs three people posting
}


@pytest.mark.parametrize("mode", sorted(MODE_MARKS))
def test_each_new_mode_draws_the_feed_on_a_phone(
    page: Page, api: httpx.Client, verified_user: dict, mode: str
) -> None:
    _post(api, verified_user["access_token"], f"Mode check {uuid.uuid4().hex[:6]}.")
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": 375, "height": 800})
    _sign_in(page, verified_user["access_token"])
    page.goto(f"/{mode}")
    mark = page.get_by_test_id(MODE_MARKS[mode])
    if mode in MODE_MARK_ALTERNATIVES:
        mark = mark.or_(page.get_by_test_id(MODE_MARK_ALTERNATIVES[mode]))
    expect(mark.first).to_be_visible()
    overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
    assert overflow <= 0, f"/{mode} scrolls sideways by {overflow}px"
    assert errors == []


def test_deck_draws_the_next_card(page: Page, api: httpx.Client, verified_user: dict) -> None:
    for n in range(2):
        _post(api, verified_user["access_token"], f"Card {n} {uuid.uuid4().hex[:6]}.")
    _sign_in(page, verified_user["access_token"])
    page.goto("/deck")
    position = page.get_by_test_id("deck-position")
    expect(position).to_contain_text("1 of")
    page.keyboard.press("ArrowRight")
    expect(position).to_contain_text("2 of")


def test_astrology_works_out_a_sign_from_a_birthday_and_keeps_only_the_sign(
    page: Page, api: httpx.Client, verified_user: dict
) -> None:
    headers = {"Authorization": f"Bearer {verified_user['access_token']}"}
    _post(api, verified_user["access_token"], f"Star check {uuid.uuid4().hex[:6]}.")
    _sign_in(page, verified_user["access_token"])
    page.goto("/astrology")
    expect(page.get_by_test_id("my-sign")).to_contain_text("(picked at random)")

    page.get_by_text("Set your sign (optional)").click()
    page.get_by_label("Birthday month").select_option("8")
    page.get_by_label("Birthday day").fill("1")
    with page.expect_request(lambda r: r.method == "PUT" and "/profile/me" in r.url) as put:
        page.get_by_role("button", name="Work it out").click()
    assert put.value.post_data_json == {"zodiac_sign": "Leo"}  # no birthday sent
    expect(page.get_by_test_id("my-sign")).to_contain_text("Leo (your choice)")

    assert api.get("/profile/me", headers=headers).json()["zodiac_sign"] == "Leo"
    page.reload()
    expect(page.get_by_test_id("my-sign")).to_contain_text("Leo (your choice)")


# Every town has a radio under this id (frontend data/town.*.ts), whichever build runs.
TOWN_RADIO = "town-radio"
AVATAR_HALF = {"gender": "girl", "skin_tone": "olive", "hairstyle": "curly", "clothing": "jacket"}


def test_the_town_radio_opens_radio_inside_amble_and_escape_closes_it(
    page: Page, api: httpx.Client, verified_user: dict
) -> None:
    """A venue in Amble opens the mode's own page over the town (Phase 5)."""
    _post(api, verified_user["access_token"], f"On the air {uuid.uuid4().hex[:6]}.")
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    _amble_ready(page, api, verified_user["access_token"])
    _face(page, TOWN_RADIO)
    expect(page.get_by_test_id("amble-venue-enter")).to_contain_text("Radio")
    page.keyboard.press("Enter")

    overlay = page.get_by_role("dialog", name="Radio, inside Amble")
    expect(overlay).to_be_visible()
    mode = page.frame_locator("[data-testid=amble-mode-frame]")
    expect(mode.get_by_test_id("now-playing")).to_be_visible()
    expect(mode.get_by_test_id("settings-gear-btn")).to_have_count(0)  # no corner buttons in town

    mode.locator("body").press("Escape")
    expect(overlay).to_have_count(0)
    expect(page.get_by_test_id("amble-dialogue-frame")).to_have_count(0)
    assert errors == []


def _amble_ready(page: Page, api: httpx.Client, token: str) -> None:
    headers = {"Authorization": f"Bearer {token}"}
    api.put(
        "/amble/avatar",
        json={"avatar": {"left": AVATAR_HALF, "right": AVATAR_HALF}},
        headers=headers,
    ).raise_for_status()
    _sign_in(page, token)
    page.goto("/amble")
    # Ready: the game's canvas is drawn and the loading note is gone. (The
    # zoom button used to stand in for this; it is a development-only tool.)
    expect(page.get_by_test_id("amble-canvas-host").locator("canvas")).to_be_visible()
    expect(page.get_by_test_id("amble-loading")).to_have_count(0)
    expect(page.get_by_test_id("amble-error")).to_have_count(0)


def _face(page: Page, entity_id: str) -> None:
    """What the scene sends when the avatar faces an anchor and presses E."""
    page.evaluate(
        """id => window.dispatchEvent(new CustomEvent("amble:interact", {
            detail: {entity: {id, type: "object", position: {tileX: 0, tileY: 0}}}}))""",
        entity_id,
    )


def test_a_dungeon_wall_shows_a_post_from_the_readers_feed(
    page: Page, api: httpx.Client, verified_user: dict
) -> None:
    """Doomscroll Dungeon walked in Amble: wall scratchings are the reader's own feed (Phase 5)."""
    # The public showcase pairs the public API with the demo town, which has no
    # dungeon; the private edition is the one that serves the /admin routes.
    paths = api.get("/openapi.json").raise_for_status().json()["paths"]
    if not any(path.startswith("/admin") for path in paths):
        pytest.skip("this build's town has no dungeon (the public demo town)")
    _post(api, verified_user["access_token"], f"Scratched in stone {uuid.uuid4().hex[:6]}.")
    _amble_ready(page, api, verified_user["access_token"])
    _face(page, "dungeon-1-scratch-1")
    # Some feed post, by its author: the stack is shared, so it may be another
    # test's post, even one behind a content warning (no text until opened).
    expect(page.get_by_test_id("amble-dialogue-speaker")).to_have_text(re.compile(r"^@\S+$"))
