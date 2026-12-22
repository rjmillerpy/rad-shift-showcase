"""Group chats in real browsers: joining, live messages, shared posts, acting by a rule, and appeals."""

import uuid
from collections.abc import Callable

import httpx
import psycopg2
from playwright.sync_api import Page, expect

from e2e.helpers import DB_DSN

LIVE_TIMEOUT_MS = 10_000
Person = Callable[[], tuple[str, str, Page]]


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _send(page: Page, chat: str, text: str) -> None:
    page.get_by_label(f"Message {chat}").fill(text)
    page.get_by_role("button", name="Send", exact=True).click()
    expect(page.get_by_role("log").get_by_text(text, exact=True)).to_be_visible()


def _start_chat(page: Page, invite: str) -> str:
    name = f"pier {uuid.uuid4().hex[:6]}"
    page.goto("/groups")
    page.get_by_role("button", name="New chat").click()
    page.get_by_label("Name", exact=True).fill(name)
    page.get_by_label("Who to invite").fill(invite)
    page.get_by_label("Rules of your own").fill("No spoilers")
    page.get_by_role("button", name="Start chat").click()
    expect(page.get_by_role("heading", name=name)).to_be_visible()
    return name


def _make_moderator(username: str) -> None:
    conn = psycopg2.connect(DB_DSN)
    with conn, conn.cursor() as cur:
        # Admin tools need two-step sign-in on; this one never signs in again,
        # so marking it on is enough (e2e/test_two_step.py tests the real thing).
        cur.execute(
            "UPDATE users SET is_admin = true,"
            " two_step_on_at = extract(epoch from now())::int WHERE username = %s",
            (username,),
        )
        assert cur.rowcount == 1
    conn.close()


def test_a_chat_from_invitation_to_ban(api: httpx.Client, person: Person) -> None:
    ann, _, ann_page = person()
    ben, ben_token, ben_page = person()
    ben_page.goto("/groups")
    name = _start_chat(ann_page, ben)

    # The invitation reaches Ben's open page; he reads the rules, then joins.
    invitation = ben_page.get_by_role("region", name=f"Invitation to {name}")
    expect(invitation).to_contain_text("No spoilers", timeout=LIVE_TIMEOUT_MS)
    invitation.get_by_role("button", name="Accept the rules and join").click()
    expect(ben_page.get_by_role("heading", name=name)).to_be_visible()

    # Messages and reactions cross without a reload.
    _send(ann_page, name, "who's on the pier?")
    heard = ben_page.get_by_role("log").get_by_text("who's on the pier?", exact=True)
    expect(heard).to_be_visible(timeout=LIVE_TIMEOUT_MS)
    ben_page.get_by_role("button", name="React", exact=True).click()
    ben_page.get_by_role("button", name="React 🔥").click()
    expect(ann_page.get_by_role("button", name="🔥 1, add yours")).to_be_visible(
        timeout=LIVE_TIMEOUT_MS
    )

    # A post sent from its own page into the chat is the real one: Ann's like counts on it.
    text = f"sunset {uuid.uuid4().hex[:6]}"
    api.post("/posts/add", data={"text": text}, headers=_auth(ben_token)).raise_for_status()
    post = api.get(f"/profile/{ben}").json()["posts"][0]
    ben_page.goto(f"/groups?share={post['id']}")
    ben_page.get_by_role("button", name=name).click()
    shared = ann_page.get_by_role("log").get_by_text(text, exact=True)
    expect(shared).to_be_visible(timeout=LIVE_TIMEOUT_MS)
    with ann_page.expect_response(lambda r: "/posts/like/" in r.url and r.request.method == "POST"):
        ann_page.get_by_role("log").get_by_role(
            "button", name="more"
        ).click()  # like sits under "more"
        ann_page.get_by_title("Like").click()
    assert api.get(f"/profile/{ben}").json()["posts"][0]["likes"] == 1

    # Ann removes a message by the chat's rule: everyone sees which, and it's in the log.
    _send(ben_page, name, "the butler did it")
    spoiler = ann_page.get_by_role("listitem").filter(has_text="the butler did it")
    expect(spoiler).to_be_visible(timeout=LIVE_TIMEOUT_MS)
    spoiler.get_by_role("button", name="Remove", exact=True).click()
    dialog = ann_page.get_by_role("dialog")
    expect(dialog.get_by_role("button", name="Confirm")).to_be_disabled()
    dialog.get_by_label("Which rule did they break?").select_option(label="1. No spoilers")
    dialog.get_by_role("button", name="Confirm").click()
    expect(ben_page.get_by_text("Message removed. Rule 1: No spoilers")).to_be_visible(
        timeout=LIVE_TIMEOUT_MS
    )
    ben_page.get_by_role("button", name="People, rules and log").click()
    ben_page.get_by_role("tab", name="Log").click()
    expect(ben_page.get_by_text(f"{ann} removed a message by {ben}")).to_be_visible()

    # Banned for a day: Ben's open page says so, with the rule and the end.
    ann_page.get_by_role("button", name="People, rules and log").click()
    row = ann_page.get_by_role("listitem", name=ben)
    row.get_by_role("button", name="Remove or ban").click()
    dialog.get_by_label("Which rule did they break?").select_option("site:spam")
    dialog.get_by_label("What happens").select_option("1")
    dialog.get_by_role("button", name="Confirm").click()
    notice = ben_page.get_by_role("main").get_by_role("alert")
    expect(notice).to_contain_text("Site rule: Spam", timeout=LIVE_TIMEOUT_MS)


def test_an_invite_link(person: Person) -> None:
    _, _, ann_page = person()
    _, _, cyd_page = person()
    name = _start_chat(ann_page, "")
    ann_page.get_by_role("button", name="People, rules and log").click()
    ann_page.get_by_text("Invite links").click()
    ann_page.get_by_role("button", name="Make a link").click()
    link = ann_page.get_by_label("Invite link").input_value()
    cyd_page.goto(link)
    expect(cyd_page.get_by_text("No spoilers")).to_be_visible()
    cyd_page.get_by_role("button", name="Accept the rules and join").click()
    _send(cyd_page, name, "made it")


def test_a_suspension_is_explained_and_can_be_appealed(api: httpx.Client, person: Person) -> None:
    boss, _, boss_page = person()
    dee, dee_token, dee_page = person()
    other, _, other_page = person()
    plea = f"That was one link {uuid.uuid4().hex[:6]}"
    _make_moderator(boss)
    _make_moderator(other)

    boss_page.goto("/admin/users")
    boss_page.get_by_placeholder("Search by username or email...").fill(dee)
    row = boss_page.get_by_role("row").filter(has_text=dee)
    row.get_by_role("button", name="Suspend", exact=True).click()
    boss_page.get_by_label("Rule broken").select_option("spam")
    boss_page.get_by_label("Why").fill("Bulk ads")
    boss_page.get_by_role("button", name="Suspend them").click()
    expect(row).to_contain_text("SUSPENDED until")

    # Anything Dee opens leads to what happened, why, and how to appeal.
    dee_page.goto("/groups")
    expect(dee_page.get_by_role("heading", name="Decisions about you")).to_be_visible()
    expect(dee_page.get_by_text("Bulk ads")).to_be_visible()
    dee_page.get_by_role("button", name="Appeal", exact=True).click()
    dee_page.get_by_role("textbox").fill(plea)
    dee_page.get_by_role("button", name="Send appeal").click()
    expect(dee_page.get_by_text("waiting for a moderator")).to_be_visible()

    # Not for the moderator who decided it: another one answers, and it's undone.
    for page in (boss_page, other_page):
        page.goto("/admin/moderation")
        page.get_by_role("button", name="Appeals").click()
        expect(page.get_by_text(plea)).to_be_visible()
    expect(boss_page.get_by_text("another moderator has to look").first).to_be_visible()
    other_page.get_by_label("Your answer").last.fill("Fair enough")
    other_page.get_by_role("button", name="Overturn and undo it").last.click()
    expect(other_page.get_by_text(plea)).to_have_count(0)
    api.get("/groups", headers=_auth(dee_token)).raise_for_status()
