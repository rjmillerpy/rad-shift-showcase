"""Phase 4 slice 2 in a real browser: today's picks on the home page, and a post
"from the other side" partway down a feed."""

import time
import uuid

import httpx
from playwright.sync_api import Page, expect

from e2e.helpers import compose, latest_post_id, verification_token_for

SHOTS = None  # set to a folder to keep screenshots while checking by eye
LONG = (
    "The council's own figures show the bus lane cut journey times by four minutes, "
    "but footfall on the high street fell over the same months. Both things can be "
    "true; the question is which one we're willing to pay for, and who pays it."
)


def _shot(page: Page, name: str) -> None:
    if SHOTS:
        page.screenshot(path=f"{SHOTS}/{name}.png", full_page=True)


def _someone(api: httpx.Client) -> tuple[str, dict]:
    name = f"e2e_{uuid.uuid4().hex[:10]}"
    login = {"username": name, "password": f"pw-{uuid.uuid4().hex}"}
    signup = {**login, "email": f"{name}@example.com", "birthdate": "1990-05-17"}
    api.post("/auth/signup", json=signup).raise_for_status()
    api.get("/auth/verify", params={"token": verification_token_for(name)}).raise_for_status()
    token = api.post("/auth/login", json=login).raise_for_status().json()["access_token"]
    api.cookies.clear()
    return name, {"Authorization": f"Bearer {token}"}


def _fresh_fit(api: httpx.Client) -> None:
    """The fit is made at most hourly per process; a restart makes the next one fresh."""
    compose("restart", "backend")
    for _ in range(60):
        try:
            if api.get("/health").status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(1)
    raise AssertionError("backend didn't come back")


def _post(api: httpx.Client, who: tuple[str, dict], text: str, **form: str) -> int:
    api.post("/posts/add", data={"text": text, **form}, headers=who[1]).raise_for_status()
    return latest_post_id(who[0])


def test_todays_picks_open_like_and_show_up_in_past_picks(person):
    _, _, page = person()
    page.goto("/")
    picks = page.get_by_role("region", name="might be your thing")
    expect(picks).to_be_visible()
    puzzle = picks.get_by_role("article").first
    title = puzzle.get_by_role("heading").inner_text()
    puzzle.get_by_role("button", name="take a look").click()
    puzzle.get_by_role("button", name="hint").click()
    into = puzzle.get_by_role("button", name="into it")
    into.click()
    expect(into).to_have_attribute("aria-pressed", "true")
    _shot(page, "picks-home")

    puzzle.get_by_role("button", name="something else").click()
    expect(puzzle.get_by_role("heading")).not_to_have_text(title)

    page.goto("/picks/past")
    expect(page.get_by_text(title)).to_be_visible()
    _shot(page, "picks-past")


def test_a_post_from_the_other_side_after_the_twentieth(person, api):
    me_name, me_token, page = person()
    me = (me_name, {"Authorization": f"Bearer {me_token}"})
    # Three authors a side, so every reader has six pairs on the axis, not two:
    # with only two, the fit sometimes left `me` just inside the middle on a
    # busy database (CI runs the whole suite first) and no post came back.
    wests = [_someone(api) for _ in range(3)]
    easts = [_someone(api) for _ in range(3)]
    west, east = wests[0], easts[0]
    camp_a = [me, _someone(api), _someone(api)]
    camp_b = [_someone(api), _someone(api), _someone(api)]
    west_posts = [_post(api, w, f"west {n}") for w in wests for n in range(2)]
    east_posts = [_post(api, e, f"east {n}") for e in easts for n in range(2)]
    for readers, liked, other in (
        (camp_a, west_posts, east_posts),
        (camp_b, east_posts, west_posts),
    ):
        for reader in readers:
            for post in liked:
                api.post(f"/posts/like/{post}", headers=reader[1]).raise_for_status()
            for target in other[::2]:  # push back once on each author on the other side
                _post(api, reader, "not sure about this", parent_post_id=str(target),
                      is_reply="true", reply_intent="pushing_back")  # fmt: skip
    long_id = _post(api, east, LONG)
    for n in range(60):  # enough other posts that the long one isn't in the first 20
        _post(api, camp_b[n % 3] if n % 3 else west, f"just a post, number {n}")

    _fresh_fit(api)
    picked = api.get("/learning/other-side", headers=me[1]).raise_for_status().json()["post"]
    assert picked, "no post from the other side came back: the fit didn't place `me` far enough out"
    page.goto("/agora")
    card = page.get_by_role("region", name="from the other side")
    expect(card).to_be_visible(timeout=20_000)
    expect(card.get_by_text("The council's own figures show")).to_be_visible()
    card.get_by_role("button", name="more options").click()
    card.get_by_role("button", name="why am i seeing this").click()
    expect(card.get_by_text("not because it's right")).to_be_visible()
    _shot(page, "other-side")
    card.get_by_role("button", name="fewer like this").click()
    expect(page.get_by_text("ok, fewer of those")).to_be_visible()
    assert long_id
