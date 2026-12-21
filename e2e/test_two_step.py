"""Two-step sign-in in a real browser: set up with the key the page shows,
save backup codes, then sign in with a code, and with a backup code."""

import base64
import hashlib
import hmac
import re
import struct
import time

from playwright.sync_api import Page, expect

from e2e.test_accounts import _sign_in, _signed_in


def _code(key: str, steps_ahead: int = 0) -> str:
    """What an authenticator app shows for this key (RFC 6238)."""
    secret = base64.b32decode(key + "=" * (-len(key) % 8))
    counter = int(time.time()) // 30 + steps_ahead
    mac = hmac.new(secret, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = mac[-1] & 0x0F
    number = struct.unpack(">I", mac[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(number % 1_000_000).zfill(6)


def _key_on(page: Page) -> str:
    shown = page.get_by_text(re.compile(r"^([A-Z2-7]{4}\s?)+[A-Z2-7]{0,4}$")).first
    expect(shown).to_be_visible()
    return "".join(shown.inner_text().split())


def _sign_out(page: Page) -> None:
    page.evaluate("localStorage.clear(); sessionStorage.clear()")
    page.context.clear_cookies()


def test_turn_on_then_sign_in_with_a_code_and_a_backup_code(
    page: Page, verified_user: dict
) -> None:
    name, password = verified_user["username"], verified_user["password"]
    _sign_in(page, name, password)
    expect(page).not_to_have_url(re.compile("/login"))
    _signed_in(page, name)

    page.get_by_label("Password to turn on two-step sign-in", exact=True).fill(password)
    page.get_by_role("button", name="Set up").click()
    expect(page.get_by_role("img", name="QR code for your authenticator app")).to_be_visible()
    key = _key_on(page)
    page.get_by_label("Code from the app", exact=True).fill(_code(key))
    page.get_by_role("button", name="Turn on").click()
    codes = page.get_by_text(re.compile(r"^[a-z2-9]{5}-[a-z2-9]{5}$"))
    expect(codes).to_have_count(10)
    backup = codes.first.inner_text()
    page.get_by_role("button", name="Done").click()
    expect(page.get_by_text("Two-step sign-in is on.")).to_be_visible()

    # The password alone isn't enough any more; the next code is.
    _sign_out(page)
    _sign_in(page, name, password)
    expect(page.get_by_role("heading", name="Enter your code")).to_be_visible()
    page.get_by_label("Code", exact=True).fill(_code(key, steps_ahead=1))
    page.get_by_role("button", name="Continue").click()
    expect(page).not_to_have_url(re.compile("/login"))
    _signed_in(page, name)

    # A backup code works once instead of the app.
    _sign_out(page)
    _sign_in(page, name, password)
    page.get_by_label("Code", exact=True).fill(backup)
    page.get_by_role("button", name="Continue").click()
    expect(page).not_to_have_url(re.compile("/login"))
    _signed_in(page, name)
    expect(page.get_by_text(re.compile("Backup codes left: 9"))).to_be_visible()
