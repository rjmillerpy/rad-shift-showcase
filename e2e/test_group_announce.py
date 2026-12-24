"""Announcement chats in a real browser: a poster reviews the audience before
publishing and opens a thread; a member has no composer and replies in it."""

import httpx
from playwright.sync_api import expect


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _announcements(api: httpx.Client, owner_token: str, other: str, other_token: str) -> int:
    made = api.post(
        "/groups",
        json={"name": "pier news", "rules": ["Be kind"], "usernames": [other], "announce": True},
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


def test_a_poster_publishes_after_seeing_the_audience_and_a_member_replies(person, api):
    ann, ann_token, ann_page = person()
    ben, ben_token, ben_page = person()
    chat = _announcements(api, ann_token, ben, ben_token)

    ann_page.goto(f"/groups/{chat}")
    expect(ann_page.get_by_role("tab", name="board")).to_have_count(0)
    ann_page.get_by_role("textbox", name="announcement").fill("the pier opens at 9 on saturday")
    ann_page.get_by_role("button", name="review post").click()
    review = ann_page.get_by_role("dialog", name="review post")
    expect(review.get_by_text("2 people · 0 notified")).to_be_visible()
    expect(review.get_by_text("posting as")).to_be_visible()
    review.get_by_role("button", name="post announcement").click()
    expect(review).to_be_hidden()
    expect(ann_page.get_by_text("the pier opens at 9 on saturday")).to_be_visible()
    ann_page.get_by_role("button", name="open a thread").click()
    expect(ann_page.get_by_role("button", name="reply in thread")).to_be_visible()

    ben_page.goto(f"/groups/{chat}")
    expect(ben_page.get_by_text("the pier opens at 9 on saturday")).to_be_visible()
    expect(ben_page.get_by_role("textbox", name="announcement")).to_have_count(0)
    ben_page.get_by_role("button", name="reply in thread").click()
    thread = ben_page.get_by_role("region", name="thread")
    thread.get_by_role("textbox").fill("is there parking?")
    sending = lambda r: "/messages" in r.url and r.request.method == "POST"  # noqa: E731
    with ben_page.expect_response(sending) as sent:
        thread.get_by_role("button", name="send").click()
    assert sent.value.ok
    expect(thread.get_by_text("is there parking?")).to_be_visible()
