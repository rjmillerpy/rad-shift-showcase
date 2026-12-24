"""Group chats slice 2, stage A in a real browser: an admin turns on channels,
threads and pins; someone else posts in a channel, opens a thread and replies;
the admin pins a message and slows the channel down."""

import httpx
from playwright.sync_api import Page, expect


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _group(api: httpx.Client, owner_token: str, other: str, other_token: str) -> int:
    """A chat with two people in it, set up through the API."""
    made = api.post(
        "/groups", json={"name": "the window seat", "rules": ["stay on topic"], "usernames": [other]},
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


def _tools_on(api: httpx.Client, chat: int, token: str) -> int:
    """Channels, threads and pins on, plus one channel; returns the channel's id."""
    api.put(
        f"/groups/{chat}/tools",
        json={"channels": True, "threads": True, "polls_events": False, "pins": True},
        headers=_auth(token),
    ).raise_for_status()  # fmt: skip
    return api.post(
        f"/groups/{chat}/channels", json={"name": "walks"}, headers=_auth(token)
    ).raise_for_status().json()["id"]  # fmt: skip


def _say(api: httpx.Client, chat: int, token: str, text: str, **fields: int) -> int:
    data = {"text": text, **{key: str(value) for key, value in fields.items()}}
    return api.post(
        f"/groups/{chat}/messages", data=data, headers=_auth(token)
    ).raise_for_status().json()["id"]  # fmt: skip


def _open_channel(page: Page, chat: int, name: str) -> None:
    page.goto(f"/groups/{chat}")
    expect(page.get_by_role("heading", name="the window seat")).to_be_visible()
    choice = page.get_by_role("button", name=name).first
    picker = page.get_by_role("button", name="channels").first  # phones only
    expect(choice.or_(picker)).to_be_visible()
    if not choice.is_visible():
        picker.click()
    page.get_by_role("button", name=name).first.click()
    expect(page.get_by_role("heading", name=name)).to_be_visible()


def test_a_thread_in_a_channel(person, api):
    ann, ann_token, ann_page = person()
    ben, ben_token, ben_page = person()
    chat = _group(api, ann_token, ben, ben_token)
    walks = _tools_on(api, chat, ann_token)
    root = _say(
        api, chat, ann_token, "anyone know a way round the mud by the pond?", channel_id=walks
    )
    _say(api, chat, ann_token, "main chat stays as it was")

    _open_channel(ben_page, chat, "walks")
    expect(ben_page.get_by_text("anyone know a way round the mud")).to_be_visible()
    expect(ben_page.get_by_text("main chat stays as it was")).to_have_count(0)

    ben_page.get_by_role("button", name="start a thread").first.click()
    thread = ben_page.get_by_role("region", name="thread")
    expect(thread).to_be_visible()
    thread.get_by_role("textbox").fill("the path behind the old gate is dry")
    sending = lambda r: "/messages" in r.url and r.request.method == "POST"  # noqa: E731
    with ben_page.expect_response(sending) as sent:
        thread.get_by_role("button", name="send").click()
    assert sent.value.ok
    expect(thread.get_by_text("the path behind the old gate is dry")).to_be_visible()

    replies = api.get(
        f"/groups/{chat}/messages", params={"thread": root}, headers=_auth(ann_token)
    ).raise_for_status().json()  # fmt: skip
    assert [m["text"] for m in replies["messages"]][-1] == "the path behind the old gate is dry"


def test_pins_and_slow_mode(person, api):
    ann, ann_token, ann_page = person()
    ben, ben_token, ben_page = person()
    chat = _group(api, ann_token, ben, ben_token)
    walks = _tools_on(api, chat, ann_token)
    note = _say(api, chat, ann_token, "saturday walks start at the west gate", channel_id=walks)
    api.put(
        f"/groups/{chat}/messages/{note}/pin", json={"on": True}, headers=_auth(ann_token)
    ).raise_for_status()  # fmt: skip
    api.put(
        f"/groups/{chat}/channels/{walks}/slow",
        json={"seconds": 120, "hours": 1, "rule": "site:spam"}, headers=_auth(ann_token),
    ).raise_for_status()  # fmt: skip

    _open_channel(ben_page, chat, "walks")
    ben_page.get_by_role("button", name="pinned").first.click()
    pins = ben_page.get_by_role("region", name="pinned messages")
    expect(pins.get_by_text("saturday walks start at the west gate")).to_be_visible()

    expect(ben_page.get_by_text("slow mode · one message every 2 min")).to_be_visible()
    _say(api, chat, ben_token, "see you there", channel_id=walks)
    second = api.post(
        f"/groups/{chat}/messages", data={"text": "and again", "channel_id": str(walks)},
        headers=_auth(ben_token),
    )  # fmt: skip
    assert second.status_code == 429
    assert second.headers["X-Next-Send-At"]
