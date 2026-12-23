"""Phase 4 slice 1 in a real browser: a group picks its thing for the month and
builds a shared board, each person in their own browser."""

import httpx
from playwright.sync_api import Page, expect

SHOTS = None  # set to a folder to keep screenshots while checking by eye


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _group(api: httpx.Client, owner_token: str, other: str, other_token: str) -> int:
    """A chat with two people in it, set up through the API."""
    made = api.post(
        "/groups", json={"name": "the window seat", "rules": [], "usernames": [other]},
        headers=_auth(owner_token),
    ).raise_for_status().json()  # fmt: skip
    invitation = next(
        i for i in api.get("/groups", headers=_auth(other_token)).json()["invitations"]
        if i["chat_id"] == made["id"]
    )  # fmt: skip
    api.post(
        f"/groups/invitations/{invitation['id']}/accept",
        json={"rules_version": invitation["rules_version"]}, headers=_auth(other_token),
    ).raise_for_status()  # fmt: skip
    return made["id"]


def _shot(page: Page, name: str) -> None:
    if SHOTS:
        page.screenshot(path=f"{SHOTS}/{name}.png", full_page=True)


def test_a_group_picks_its_month_and_adds_a_weekly_bit(person, api):
    ann, ann_token, ann_page = person()
    ben, ben_token, ben_page = person()
    chat = _group(api, ann_token, ben, ben_token)

    ann_page.goto(f"/groups/{chat}?tab=month")
    expect(ann_page.get_by_role("tab", name="this month")).to_have_attribute(
        "aria-selected", "true"
    )
    expect(ann_page.get_by_text("nothing on this month yet")).to_be_visible()
    ann_page.get_by_role("button", name="suggest something").click()
    ann_page.get_by_label("title").fill("trees on our street")
    ann_page.get_by_role("button", name="suggest", exact=True).click()
    suggestion = ann_page.get_by_role("article", name="trees on our street")
    expect(suggestion).to_be_visible()
    suggestion.get_by_role("button", name="start").click()
    expect(ann_page.get_by_role("heading", name="trees on our street")).to_be_visible()

    ann_page.get_by_role("button", name="add this week’s bit").click()
    ann_page.get_by_label("something to try").fill(
        "pick a tree you pass a lot. what shape are its leaves?"
    )
    ann_page.get_by_role("button", name="add bit").click()
    _shot(ann_page, "month-ann")

    ben_page.goto(f"/groups/{chat}?tab=month")
    week = ben_page.get_by_role("region", name="this week")
    expect(week.get_by_text("what shape are its leaves?")).to_be_visible()
    ben_page.get_by_role("button", name="join in").click()
    expect(ben_page.get_by_role("button", name="leave")).to_be_visible()
    _shot(ben_page, "month-ben")
    # Joining is only on ben's own list.
    ann_page.reload()
    expect(ann_page.get_by_role("button", name="join in")).to_be_visible()


def test_a_group_pins_a_claim_and_a_source_and_ties_them(person, api):
    ann, ann_token, ann_page = person()
    ben, ben_token, ben_page = person()
    chat = _group(api, ann_token, ben, ben_token)

    ann_page.goto(f"/groups/{chat}?tab=board")
    ann_page.get_by_role("button", name="new board").click()
    ann_page.get_by_label("what’s the question?").fill("later library hours?")
    ann_page.get_by_role("button", name="make board").click()
    ann_page.get_by_text("later library hours?").first.click()

    def pin(page: Page, kind: str, title: str) -> None:
        page.get_by_role("button", name="pin something").first.click()
        form = page.get_by_role("form", name="pin something")
        form.get_by_label("what’s this?").select_option(kind)
        form.get_by_label("title").fill(title)
        form.get_by_role("button", name="pin it").click()
        expect(page.get_by_role("article", name=title)).to_be_visible()

    pin(ann_page, "claim", "Keeping the library open later would bring in more people.")

    ben_page.goto(f"/groups/{chat}?tab=board")
    ben_page.get_by_text("later library hours?").first.click()
    pin(ben_page, "source", "Evening hours pilot")
    ben_page.get_by_role("button", name="connect a source").click()
    ben_page.locator("select[name=source]").select_option(label="Evening hours pilot")
    ben_page.locator("select[name=claim]").select_option(
        label="Keeping the library open later would bring in more people."
    )
    ben_page.get_by_label("this backs it").check()
    ben_page.get_by_role("button", name="connect", exact=True).click()
    expect(ben_page.get_by_text(f"connected by {ben}")).to_be_visible()
    _shot(ben_page, "board-ben")

    ann_page.reload()
    ann_page.get_by_text("later library hours?").first.click()
    expect(ann_page.get_by_role("article", name="Evening hours pilot")).to_be_visible()
    expect(ann_page.get_by_text(f"connected by {ben}")).to_be_visible()
