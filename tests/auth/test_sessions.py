"""Staying signed in, and signing out for real."""

import re
import time
from pathlib import Path

import pytest

from app.auth.constants import SESSION_COOKIE, SESSION_IDLE_SECONDS, SESSION_MAX_SECONDS
from app.auth.models import UserSession
from app.auth.sessions import UNKNOWN_DEVICE, device_label, hash_secret
from app.common.auth_jwt import AuthJWT

ROOT = Path(__file__).resolve().parents[2]
PASSWORD = "password123"
FIREFOX = "Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0"


@pytest.fixture()
def ann(create_user):
    return create_user(username="ann", password=PASSWORD)


def _login(client, agent=FIREFOX) -> tuple[dict, str]:
    """(headers, cookie) of a new sign-in, as if from a browser of its own."""
    client.cookies.clear()
    body = {"username": "ann", "password": PASSWORD}
    res = client.post("/auth/login", json=body, headers={"user-agent": agent})
    cookie = res.cookies[SESSION_COOKIE]
    client.cookies.clear()
    return {"Authorization": f"Bearer {res.json()['access_token']}"}, cookie


def _send_cookie(cookie: str, **headers: str) -> dict:
    return {"cookie": f"{SESSION_COOKIE}={cookie}", **headers}


def _works(client, headers: dict) -> bool:
    return client.get("/auth/protected", headers=headers).status_code == 200


def test_cookie_is_out_of_reach_of_page_scripts_and_other_sites(client, ann):
    res = client.post("/auth/login", json={"username": "ann", "password": PASSWORD})
    cookie = res.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie and "Path=/auth" in cookie
    assert "Secure" not in cookie  # plain http in development


def test_cookie_is_secure_on_https(client, ann, monkeypatch):
    monkeypatch.setattr("app.common.email.APP_URL", "https://example.com")
    res = client.post("/auth/login", json={"username": "ann", "password": PASSWORD})
    assert "Secure" in res.headers["set-cookie"]


def test_only_a_hash_of_the_secret_is_kept(client, ann, db_session):
    _, cookie = _login(client)
    row = db_session.query(UserSession).one()
    assert row.token_hash == hash_secret(cookie) and cookie not in row.token_hash


def test_the_cookie_buys_a_new_token(client, ann):
    _, cookie = _login(client)
    res = client.post("/auth/refresh", headers=_send_cookie(cookie))
    assert res.status_code == 200
    assert _works(client, {"Authorization": f"Bearer {res.json()['access_token']}"})


@pytest.mark.parametrize("cookie", [None, "", "made-up"])
def test_no_token_without_a_good_cookie(client, ann, cookie):
    headers = {} if cookie is None else _send_cookie(cookie)
    assert client.post("/auth/refresh", headers=headers).status_code == 401


@pytest.mark.parametrize("path", ["/auth/refresh", "/auth/logout"])
def test_another_sites_page_cannot_use_the_cookie(client, ann, path):
    headers, cookie = _login(client)
    res = client.post(path, headers=_send_cookie(cookie, origin="https://evil.example"))
    assert res.status_code == 403
    assert _works(client, headers)


@pytest.mark.parametrize(
    "change",
    [
        {"last_used_at": -SESSION_IDLE_SECONDS},
        {"created_at": -SESSION_MAX_SECONDS},
    ],
    ids=["unused-too-long", "too-old"],
)
def test_sign_ins_run_out(client, ann, db_session, change):
    headers, cookie = _login(client)
    ((column, ago),) = change.items()
    db_session.query(UserSession).update({column: int(time.time()) + ago - 1})
    db_session.commit()
    assert client.post("/auth/refresh", headers=_send_cookie(cookie)).status_code == 401
    assert not _works(client, headers)


def test_logging_out_stops_the_token_at_once(client, ann):
    headers, cookie = _login(client)
    res = client.post("/auth/logout", headers=_send_cookie(cookie))
    assert res.status_code == 200 and f'{SESSION_COOKIE}=""' in res.headers["set-cookie"]
    assert not _works(client, headers)
    assert client.post("/auth/refresh", headers=_send_cookie(cookie)).status_code == 401


def test_logging_out_without_a_cookie_is_fine(client):
    assert client.post("/auth/logout").status_code == 200


def test_a_signed_out_token_reads_as_anonymous_or_is_refused(client, ann, create_post):
    """Public pages may treat it as a visitor; they must never treat it as ann."""
    headers, cookie = _login(client)
    create_post(user=ann, text="hello")
    token = headers["Authorization"].split()[1]
    client.post("/auth/logout", headers=_send_cookie(cookie))
    posts = client.get(f"/posts/chronicle/stream?token={token}").text
    assert '"is_me": true' not in posts and '"is_me":true' not in posts
    with client.websocket_connect("/realtime/ws") as socket:
        socket.send_json({"type": "auth", "token": token})
        assert socket.receive()["type"] == "websocket.close"


def test_the_list_marks_this_device(client, ann):
    _login(client, agent="curl/8")
    here, _ = _login(client)
    rows = client.get("/auth/sessions", headers=here).json()["sessions"]
    assert [(row["device"], row["current"]) for row in rows] == [
        ("Firefox on Linux", True),
        (UNKNOWN_DEVICE, False),
    ]


def test_signing_out_one_other_device(client, ann):
    there, _ = _login(client)
    here, _ = _login(client)
    other = next(
        row
        for row in client.get("/auth/sessions", headers=here).json()["sessions"]
        if not row["current"]
    )
    assert client.delete(f"/auth/sessions/{other['id']}", headers=here).status_code == 200
    assert _works(client, here) and not _works(client, there)
    assert client.delete(f"/auth/sessions/{other['id']}", headers=here).status_code == 404


def test_you_cannot_sign_someone_else_out(client, ann, create_user, auth_header, db_session):
    headers, _ = _login(client)
    create_user(username="ben")
    target = db_session.query(UserSession).one().id
    res = client.delete(f"/auth/sessions/{target}", headers=auth_header("ben"))
    assert res.status_code == 404 and _works(client, headers)


def test_signing_out_everywhere(client, ann):
    there, cookie = _login(client)
    here, _ = _login(client)
    assert client.post("/auth/logout-everywhere", headers=here).status_code == 200
    assert not _works(client, here) and not _works(client, there)
    assert client.post("/auth/refresh", headers=_send_cookie(cookie)).status_code == 401


def test_logging_in_again_replaces_this_browsers_sign_in(client, ann, db_session):
    old, cookie = _login(client)
    body = {"username": "ann", "password": PASSWORD}
    client.post("/auth/login", json=body, headers=_send_cookie(cookie))
    assert db_session.query(UserSession).filter_by(ended_at=None).count() == 1
    assert not _works(client, old)


def test_finished_sign_ins_are_forgotten_at_the_next_login(client, ann, db_session):
    old, cookie = _login(client)
    client.post("/auth/logout", headers=_send_cookie(cookie))
    _login(client)
    assert db_session.query(UserSession).count() == 1


@pytest.mark.parametrize(
    ("agent", "label"),
    [
        (FIREFOX, "Firefox on Linux"),
        (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/140.0.0.0 Safari/537.36 Edg/140.0.0.0",
            "Edge on Windows",
        ),
        (
            "Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/140.0.0.0 Mobile Safari/537.36",
            "Chrome on Android",
        ),
        (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 "
            "(KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1",
            "Safari on iPhone",
        ),
        ("curl/8", UNKNOWN_DEVICE),
        (None, UNKNOWN_DEVICE),
    ],
)
def test_device_labels(agent, label):
    assert device_label(agent) == label


def test_a_token_without_a_session_still_works(client, ann):
    """Scripts mint these, and so did the version before sign-ins were kept."""
    assert _works(client, {"Authorization": f"Bearer {AuthJWT().create_access_token('ann')}"})


def test_every_token_check_goes_through_sessions():
    """Reading a token directly would let a signed-out one back in."""
    direct = re.compile(r"\.(jwt_required|jwt_optional|get_raw_jwt)\(")
    # ratelimit only picks whose counter to add to; the endpoint still decides.
    allowed = {"app/auth/sessions.py", "app/common/auth_jwt.py", "app/ratelimit/deps.py"}
    found = {
        str(path.relative_to(ROOT))
        for folder in ("app", "packages")
        for path in (ROOT / folder).rglob("*.py")
        if direct.search(path.read_text())
    }
    assert found == allowed
