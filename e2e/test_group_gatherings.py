"""Polls and events in a real browser: a secret vote that can change, and a
private going / maybe / can't answer the host sees only as totals."""

import os
import time

import httpx
from playwright.sync_api import Page, expect

SHOTS = os.environ.get("E2E_SHOTS")  # a folder, to keep screenshots while checking by eye


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _group(api: httpx.Client, owner_token: str, other: str, other_token: str) -> int:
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
    api.put(
        f"/groups/{made['id']}/tools",
        json={"channels": False, "threads": False, "polls_events": True, "pins": False},
        headers=_auth(owner_token),
    ).raise_for_status()  # fmt: skip
    return made["id"]


def _shot(page: Page, name: str) -> None:
    if SHOTS:
        page.screenshot(path=f"{SHOTS}/{name}.png")


def test_a_secret_vote_and_a_private_answer(person, api):
    ann, ann_token, ann_page = person()
    ben, ben_token, ben_page = person()
    chat = _group(api, ann_token, ben, ben_token)
    day = int(time.time()) + 86_400
    api.post(
        f"/groups/{chat}/polls",
        json={"question": "which day for the walk?", "options": ["saturday", "sunday"],
              "closes_at": day},
        headers=_auth(ann_token),
    ).raise_for_status()  # fmt: skip
    api.post(
        f"/groups/{chat}/events",
        json={"title": "pier walk", "starts_at": day + 3600, "ends_at": day + 7200,
              "time_zone": "Europe/London", "location": "the west gate"},
        headers=_auth(ann_token),
    ).raise_for_status()  # fmt: skip

    ben_page.goto(f"/groups/{chat}")
    ben_page.get_by_role("radio", name="sunday").check()
    ben_page.get_by_role("button", name="vote", exact=True).click()
    expect(ben_page.get_by_role("button", name="change vote")).to_be_visible()
    expect(ben_page.get_by_text("tie")).to_have_count(0)  # no totals before the close

    answers = ben_page.get_by_role("group", name="coming along?")
    answers.get_by_role("button", name="going").click()
    expect(answers.get_by_role("button", name="going")).to_have_attribute("aria-pressed", "true")
    expect(ben_page.get_by_text("saved · going")).to_be_visible()
    _shot(ben_page, "gatherings-member")

    rows = api.get(f"/groups/{chat}/messages", headers=_auth(ann_token)).json()["messages"]
    poll = next(m["poll"] for m in rows if m["poll"])
    event = next(m["event"] for m in rows if m["event"])
    assert poll["totals"] is None and poll["my_choice"] is None  # ann can't see ben's vote
    assert event["host_totals"] is None  # fewer than three answers: no totals even for the host

    ben_page.get_by_role("button", name="clear answer").click()
    expect(answers.get_by_role("button", name="going")).to_have_attribute("aria-pressed", "false")
