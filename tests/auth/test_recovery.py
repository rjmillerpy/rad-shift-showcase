"""Resetting a password, changing it, and changing the email address."""

import time

import pytest

from app.auth.constants import MAX_ACCOUNT_LINKS_PER_HOUR, SESSION_COOKIE
from app.auth.models import AccountLink, User

PASSWORD = "password123"
NEW = "another-pass-9"


@pytest.fixture()
def outbox(monkeypatch):
    """Emails as (to, subject, link), instead of sending them."""
    sent = []
    monkeypatch.setattr("app.common.email.RESEND_API_KEY", None)
    monkeypatch.setattr("app.common.email.SMTP_HOST", None)
    monkeypatch.setattr(
        "app.common.email._send_via_console",
        lambda to, subject, link: sent.append((to, subject, link)) or True,
    )
    return sent


@pytest.fixture()
def ann(create_user):
    return create_user(username="ann", password=PASSWORD, email="ann@test.com")


def _login(client, password=PASSWORD, username="ann"):
    res = client.post("/auth/login", json={"username": username, "password": password})
    client.cookies.clear()
    return res


def _headers(client, **kw) -> dict:
    return {"Authorization": f"Bearer {_login(client, **kw).json()['access_token']}"}


def _token(outbox) -> str:
    return outbox[-1][2].split("token=")[1]


def _ask_reset(client, email="ann@test.com"):
    return client.post("/auth/forgot-password", json={"email": email})


def _reset(client, token, password=NEW):
    return client.post("/auth/reset-password", json={"token": token, "password": password})


# ── Forgotten password ────────────────────────────────────────────────────


def test_reset_changes_the_password_and_signs_out_everywhere(client, ann, outbox):
    headers = _headers(client)
    _ask_reset(client, "  Ann@TEST.com ")  # addresses aren't case-sensitive
    assert outbox[0][0] == "ann@test.com" and "/reset-password?token=" in outbox[0][2]
    assert _reset(client, _token(outbox)).status_code == 200
    assert _login(client).status_code == 401
    assert _login(client, NEW).status_code == 200
    assert client.get("/auth/protected", headers=headers).status_code == 401
    assert outbox[-1][1] == "Your rad-shift password was changed"


def test_the_answer_does_not_say_who_has_an_account(client, ann, outbox):
    known, unknown = _ask_reset(client), _ask_reset(client, "nobody@test.com")
    assert known.status_code == unknown.status_code == 200
    assert known.json() == unknown.json()
    assert len(outbox) == 1


def test_a_link_works_once(client, ann, outbox):
    _ask_reset(client)
    token = _token(outbox)
    assert _reset(client, token).status_code == 200
    assert _reset(client, token, "third-pass-33").status_code == 400
    assert _login(client, NEW).status_code == 200


def test_a_link_runs_out(client, ann, outbox, db_session):
    _ask_reset(client)
    db_session.query(AccountLink).update({"expires_at": int(time.time()) - 1})
    db_session.commit()
    assert _reset(client, _token(outbox)).status_code == 400


def test_a_password_that_is_too_short_does_not_use_up_the_link(client, ann, outbox):
    _ask_reset(client)
    assert _reset(client, _token(outbox), "short").status_code == 400
    assert _reset(client, _token(outbox)).status_code == 200


def test_using_one_link_cancels_the_others(client, ann, outbox):
    _ask_reset(client)
    first = _token(outbox)
    _ask_reset(client)
    assert _reset(client, _token(outbox)).status_code == 200
    assert _reset(client, first, "third-pass-33").status_code == 400


def test_an_inbox_cannot_be_flooded(client, ann, outbox):
    answers = {_ask_reset(client).text for _ in range(MAX_ACCOUNT_LINKS_PER_HOUR + 2)}
    assert len(outbox) == MAX_ACCOUNT_LINKS_PER_HOUR and len(answers) == 1


def test_only_a_hash_of_the_link_is_kept(client, ann, outbox, db_session):
    _ask_reset(client)
    assert db_session.query(AccountLink).one().token_hash != _token(outbox)


# ── Changing the password ─────────────────────────────────────────────────


def _change(client, headers, current=PASSWORD, new=NEW):
    body = {"current_password": current, "new_password": new}
    return client.put("/auth/password", json=body, headers=headers)


def test_changing_it_keeps_only_this_device_signed_in(client, ann, outbox):
    there, here = _headers(client), _headers(client)
    assert _change(client, here).status_code == 200
    assert client.get("/auth/protected", headers=here).status_code == 200
    assert client.get("/auth/protected", headers=there).status_code == 401
    assert _login(client, NEW).status_code == 200
    assert outbox[-1][0] == "ann@test.com"


@pytest.mark.parametrize(("current", "new"), [("wrong-one-1", NEW), (PASSWORD, "short")])
def test_refused_changes_leave_the_password_alone(client, ann, outbox, current, new):
    assert _change(client, _headers(client), current, new).status_code == 400
    assert _login(client).status_code == 200 and not outbox


def test_changing_the_password_cancels_links_already_sent(client, ann, outbox):
    _ask_reset(client)
    token = _token(outbox)
    _change(client, _headers(client))
    assert _reset(client, token, "third-pass-33").status_code == 400


# ── Changing the email address ────────────────────────────────────────────


def _change_email(client, headers, email="new@test.com", password=PASSWORD):
    body = {"email": email, "password": password}
    return client.post("/auth/email", json=body, headers=headers)


def _address(db_session) -> str:
    db_session.expire_all()
    return db_session.query(User).filter_by(username="ann").one().email


def test_the_address_changes_only_when_the_link_is_opened(client, ann, outbox, db_session):
    assert _change_email(client, _headers(client)).status_code == 200
    assert outbox[-1][0] == "new@test.com" and _address(db_session) == "ann@test.com"
    res = client.post("/auth/email/confirm", json={"token": _token(outbox)})
    assert res.status_code == 200 and _address(db_session) == "new@test.com"
    assert outbox[-1][0] == "ann@test.com"  # the old address is told


def test_a_reset_link_cannot_confirm_an_address(client, ann, outbox):
    _ask_reset(client)
    res = client.post("/auth/email/confirm", json={"token": _token(outbox)})
    assert res.status_code == 400
    assert _reset(client, _token(outbox)).status_code == 200  # and isn't used up by trying


@pytest.mark.parametrize(
    ("email", "password"),
    [
        ("new@test.com", "wrong-one-1"),
        ("not-an-email", PASSWORD),
        ("ann@test.com", PASSWORD),
        ("BEN@test.com", PASSWORD),
    ],
    ids=["wrong-password", "not-an-email", "same-address", "someone-elses"],
)
def test_refused_addresses(client, ann, create_user, outbox, email, password):
    create_user(username="ben", email="ben@test.com")
    assert _change_email(client, _headers(client), email, password).status_code == 400
    assert not outbox


def test_an_address_taken_in_the_meantime_is_refused(client, ann, create_user, outbox, db_session):
    _change_email(client, _headers(client))
    create_user(username="ben", email="new@test.com")
    res = client.post("/auth/email/confirm", json={"token": _token(outbox)})
    assert res.status_code == 400 and _address(db_session) == "ann@test.com"


def test_changing_the_password_cancels_a_waiting_address(client, ann, outbox, db_session):
    """Whoever got in and started moving the account away can't finish it."""
    _change_email(client, _headers(client))
    token = _token(outbox)
    _change(client, _headers(client))
    assert client.post("/auth/email/confirm", json={"token": token}).status_code == 400
    assert _address(db_session) == "ann@test.com"


def test_email_trouble_is_reported(client, ann, monkeypatch):
    monkeypatch.setattr("app.common.email.send_email_change_email", lambda *_: False)
    assert _change_email(client, _headers(client)).status_code == 503


def test_account_details(client, ann):
    assert client.get("/auth/account", headers=_headers(client)).json() == {
        "username": "ann",
        "email": "ann@test.com",
        "email_verified": True,
    }
    assert client.get("/auth/account").status_code == 401


def test_the_cookie_is_not_needed_to_reset(client, ann, outbox):
    _ask_reset(client)
    res = _reset(client, _token(outbox))
    assert SESSION_COOKIE not in res.cookies
