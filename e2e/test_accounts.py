"""Staying signed in, signing out for real, and getting back in, in real browsers.

Crosses what the unit tests mock: the cookie between two ports, CORS with
credentials, and emails, read from the stack's own mailbox.
"""

import base64
import json
import re
import time

import httpx
from playwright.sync_api import Browser, Page, expect

from e2e.helpers import MAIL_URL

MAIL_TIMEOUT_SECONDS = 10


def _emailed_link(address: str, page_name: str) -> str:
    """The link to `page_name` in the newest email to `address`; sent after the reply, so wait."""
    deadline = time.monotonic() + MAIL_TIMEOUT_SECONDS
    with httpx.Client(base_url=f"{MAIL_URL}/api/v1", timeout=10) as mailbox:
        while time.monotonic() < deadline:
            found = mailbox.get("/search", params={"query": f'to:"{address}"'}).json()["messages"]
            for message in found:
                text = mailbox.get(f"/message/{message['ID']}").json()["Text"]
                if link := re.search(rf"/{page_name}\?token=[\w-]+", text):
                    return link[0]
            time.sleep(0.2)
    raise AssertionError(f"no {page_name} email reached {address}")


def _sign_in(page: Page, username: str, password: str) -> None:
    page.goto("/login")
    page.get_by_placeholder("Username").fill(username)
    page.get_by_placeholder("Password").fill(password)
    page.get_by_role("button", name="Login", exact=True).click()


def _signed_in(page: Page, username: str) -> None:
    page.goto("/settings/account")
    expect(page.get_by_text(f"@{username}")).to_be_visible()


def _outdated_token(username: str) -> str:
    """What the browser holds after 15 minutes away."""
    claims = base64.urlsafe_b64encode(json.dumps({"sub": username, "exp": 1}).encode())
    return f"x.{claims.decode().rstrip('=')}.x"


def test_an_outdated_token_is_renewed_without_logging_in(page: Page, verified_user: dict) -> None:
    name = verified_user["username"]
    _sign_in(page, name, verified_user["password"])
    expect(page).not_to_have_url(re.compile("/login"))
    page.evaluate("t => localStorage.setItem('token', t)", _outdated_token(name))
    _signed_in(page, name)
    assert page.evaluate("localStorage.getItem('token')") != _outdated_token(name)
    cookie = next(c for c in page.context.cookies() if c["name"] == "rs_session")
    assert cookie["httpOnly"] and cookie["sameSite"] == "Lax"


def test_signing_out_everywhere_signs_out_the_other_browser(
    page: Page, browser: Browser, browser_context_args: dict, verified_user: dict
) -> None:
    name, password = verified_user["username"], verified_user["password"]
    other = browser.new_context(**browser_context_args).new_page()
    for each in (page, other):
        _sign_in(each, name, password)
        expect(each).not_to_have_url(re.compile("/login"))
    _signed_in(page, name)
    expect(page.get_by_text("This device")).to_have_count(1)
    page.get_by_role("button", name="Sign out everywhere").click()
    page.get_by_role("button", name="Confirm sign out").click()
    expect(page).to_have_url(re.compile("/login"))
    # Not goto(): the app can send it to the login page before that page has loaded.
    other.evaluate("window.location.assign('/settings/account')")
    expect(other).to_have_url(re.compile("/login"))
    other.context.close()


def test_a_forgotten_password_can_be_reset_once(page: Page, verified_user: dict) -> None:
    page.goto("/login")
    page.get_by_role("link", name="Forgot your password?").click()
    page.get_by_placeholder("Email").fill(verified_user["email"])
    page.get_by_role("button", name="Send reset link").click()
    expect(page.get_by_text("If an account uses that address")).to_be_visible()

    link = _emailed_link(verified_user["email"], "reset-password")
    page.goto(link)
    page.get_by_label("New password", exact=True).fill("a-new-password-1")
    page.get_by_role("button", name="Reset password").click()
    expect(page).to_have_url(re.compile("/login"))
    expect(page.get_by_text("signed out on every device")).to_be_visible()
    _sign_in(page, verified_user["username"], "a-new-password-1")
    expect(page).not_to_have_url(re.compile("/login"))

    page.goto(link)
    page.get_by_label("New password", exact=True).fill("a-new-password-2")
    page.get_by_role("button", name="Reset password").click()
    expect(page.get_by_text("expired or was already used")).to_be_visible()
    expect(page.get_by_role("link", name="Request another reset link")).to_be_visible()


def test_changing_the_email_address_and_password(
    page: Page, api: httpx.Client, verified_user: dict
) -> None:
    name, password = verified_user["username"], verified_user["password"]
    address = f"new_{name}@example.com"
    _sign_in(page, name, password)
    expect(page).not_to_have_url(re.compile("/login"))
    _signed_in(page, name)
    page.get_by_role("button", name="Change email").click()
    page.get_by_label("New email address").fill(address)
    page.get_by_label("Current password", exact=True).first.fill(password)
    page.get_by_role("button", name="Send confirmation link").click()
    expect(page.get_by_text(f"We've sent a link to {address}")).to_be_visible()
    expect(page.get_by_text(verified_user["email"], exact=True)).to_be_visible()

    page.goto(_emailed_link(address, "confirm-email"))
    expect(page.get_by_text("Your email address is changed.")).to_be_visible()
    page.goto("/settings/account")
    expect(page.get_by_text(address)).to_be_visible()

    page.get_by_label("Current password", exact=True).fill(password)
    page.get_by_label("New password", exact=True).fill("a-new-password-3")
    page.get_by_role("button", name="Change password").click()
    expect(page.get_by_text("Password changed.")).to_be_visible()
    login = {"username": name, "password": "a-new-password-3"}
    assert api.post("/auth/login", json=login).status_code == 200
    _signed_in(page, name)


def test_download_then_delete_then_keep_the_account(page: Page, verified_user: dict) -> None:
    name, password = verified_user["username"], verified_user["password"]
    _sign_in(page, name, password)
    expect(page).not_to_have_url(re.compile("/login"))
    _signed_in(page, name)

    # A copy of the data, as a zip, in the browser's downloads.
    page.get_by_label("Password to download your data", exact=True).fill(password)
    with page.expect_download() as download:
        page.get_by_role("button", name="Download my data").click()
    assert download.value.suggested_filename == f"radshift-data-{name}.zip"

    # Deleting asks twice, then signs out and says when.
    page.get_by_label("Password to delete your account", exact=True).fill(password)
    page.get_by_role("button", name="Delete my account").click()
    page.get_by_role("button", name="Yes, delete my account").click()
    expect(page).to_have_url(re.compile(r"/login\?deleted=\d+"))
    expect(page.get_by_text("Your account will be deleted on")).to_be_visible()

    # Signing in again keeps it, and says so.
    _sign_in(page, name, password)
    expect(page.get_by_text("Welcome back. Your account won't be deleted.")).to_be_visible()
