"""Two-step sign-in (app/auth/two_step.py)."""

import time

import pytest

from app.auth import two_step
from app.auth.models import TwoStepBackupCode, User
from app.auth.two_step import hotp, matching_step

NAME, PASSWORD = "tess", "password123"


# ── The standard's own examples ───────────────────────────────────────────

RFC_KEY = b"12345678901234567890"


@pytest.mark.parametrize(
    ("counter", "code"),
    list(enumerate(["755224", "287082", "359152", "969429", "338314", "254676", "287922"])),
)
def test_hotp_matches_rfc_4226(counter, code):
    assert hotp(RFC_KEY, counter) == code


@pytest.mark.parametrize(
    ("when", "code"),
    [
        (59, "94287082"),
        (1111111109, "07081804"),
        (1234567890, "89005924"),
        (2000000000, "69279037"),
    ],
)
def test_totp_matches_rfc_6238(when, code):
    assert hotp(RFC_KEY, when // 30, digits=8) == code


def test_a_code_works_one_step_either_side_and_never_twice():
    now = 1_000_000_000
    step = now // 30
    for drift in (-1, 0, 1):
        assert matching_step(RFC_KEY, hotp(RFC_KEY, step + drift), now, None) == step + drift
    assert matching_step(RFC_KEY, hotp(RFC_KEY, step + 2), now, None) is None
    assert matching_step(RFC_KEY, hotp(RFC_KEY, step), now, step) is None
    assert matching_step(RFC_KEY, "12 34 5x", now, None) is None


def test_setup_link_is_what_authenticator_apps_read():
    link = two_step.setup_link("tess", RFC_KEY)
    assert link == (
        "otpauth://totp/RadShift%3Atess?secret=GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
        "&issuer=RadShift&digits=6&period=30"
    )


# ── Turning it on ─────────────────────────────────────────────────────────


def _key(db_session, name=NAME):
    user = db_session.query(User).filter_by(username=name).one()
    db_session.refresh(user)
    return two_step._open(user.two_step_secret)


def _code(db_session, name=NAME, offset=0):
    return hotp(_key(db_session, name), int(time.time()) // 30 + offset)


def _turn_on(client, db_session, headers):
    setup = client.post("/auth/two-step/start", json={"password": PASSWORD}, headers=headers)
    assert setup.status_code == 200, setup.text
    done = client.post("/auth/two-step/confirm", json={"code": _code(db_session)}, headers=headers)
    assert done.status_code == 200, done.text
    return setup.json(), done.json()["codes"]


@pytest.fixture()
def tess(client, create_user, auth_header):
    create_user(username=NAME, password=PASSWORD)
    return auth_header(NAME)


def _login(client, password=PASSWORD):
    return client.post("/auth/login", json={"username": NAME, "password": password})


def test_setting_up_needs_the_password_and_a_working_code(client, db_session, tess):
    wrong = client.post("/auth/two-step/start", json={"password": "nope"}, headers=tess)
    assert wrong.status_code == 400
    assert (
        client.post("/auth/two-step/confirm", json={"code": "123456"}, headers=tess).json()[
            "detail"
        ]
        == two_step.NOT_STARTED
    )

    setup = client.post("/auth/two-step/start", json={"password": PASSWORD}, headers=tess).json()
    assert setup["setup_link"].startswith("otpauth://totp/RadShift%3Atess?secret=")
    assert setup["key"] == two_step.readable_key(_key(db_session))
    bad = client.post("/auth/two-step/confirm", json={"code": "000000"}, headers=tess)
    assert bad.status_code == 400
    assert client.get("/auth/two-step", headers=tess).json()["on"] is False
    assert _login(client).json()["second_step_pass"] is None  # not on until confirmed

    good = client.post("/auth/two-step/confirm", json={"code": _code(db_session)}, headers=tess)
    codes = good.json()["codes"]
    assert len(codes) == 10 and len(set(codes)) == 10
    assert all(len(c) == 11 and c[5] == "-" for c in codes)
    status = client.get("/auth/two-step", headers=tess).json()
    assert status == {"on": True, "backup_codes_left": 10, "required": False}


def test_the_key_and_backup_codes_are_never_stored_readable(client, db_session, tess):
    setup, codes = _turn_on(client, db_session, tess)
    user = db_session.query(User).filter_by(username=NAME).one()
    assert setup["key"] not in user.two_step_secret
    stored = {row.code_hash for row in db_session.query(TwoStepBackupCode)}
    assert len(stored) == 10
    assert not {c.replace("-", "") for c in codes} & stored


def test_turning_it_on_signs_out_every_other_device(client, db_session, tess):
    other = _login(client).json()["access_token"]
    mine = _login(client).json()["access_token"]
    _turn_on(client, db_session, {"Authorization": f"Bearer {mine}"})
    assert (
        client.get("/auth/sessions", headers={"Authorization": f"Bearer {mine}"}).status_code == 200
    )
    assert (
        client.get("/auth/sessions", headers={"Authorization": f"Bearer {other}"}).status_code
        == 401
    )


# ── Signing in ────────────────────────────────────────────────────────────


def test_the_password_alone_gets_a_pass_but_no_session(client, db_session, tess):
    _turn_on(client, db_session, tess)
    first = _login(client)
    assert first.status_code == 200
    body = first.json()
    assert body["access_token"] == "" and body["second_step_pass"]
    assert "rs_session" not in first.cookies
    # The pass is no token: nothing accepts it.
    pass_header = {"Authorization": f"Bearer {body['second_step_pass']}"}
    assert client.get("/auth/sessions", headers=pass_header).status_code in (401, 422)

    second = client.post(
        "/auth/login/code",
        json={"second_step_pass": body["second_step_pass"], "code": _code(db_session, offset=1)},
    )
    assert second.status_code == 200, second.text
    token = second.json()["access_token"]
    assert (
        client.get("/auth/sessions", headers={"Authorization": f"Bearer {token}"}).status_code
        == 200
    )


def test_a_code_works_once(client, db_session, tess):
    _turn_on(client, db_session, tess)
    code = _code(db_session, offset=1)
    for expected in (200, 400):
        pass_ = _login(client).json()["second_step_pass"]
        reply = client.post("/auth/login/code", json={"second_step_pass": pass_, "code": code})
        assert reply.status_code == expected


def test_a_backup_code_works_once(client, db_session, tess):
    _, codes = _turn_on(client, db_session, tess)
    for expected in (200, 400):
        pass_ = _login(client).json()["second_step_pass"]
        reply = client.post(
            "/auth/login/code", json={"second_step_pass": pass_, "code": codes[0].upper()}
        )
        assert reply.status_code == expected
    assert client.get("/auth/two-step", headers=tess).json()["backup_codes_left"] == 9


def test_a_pass_dies_with_a_password_change_and_is_no_good_forged(client, db_session, tess):
    _turn_on(client, db_session, tess)
    pass_ = _login(client).json()["second_step_pass"]
    user = db_session.query(User).filter_by(username=NAME).one()
    user.set_password("another-password-9")
    db_session.commit()
    stale = client.post(
        "/auth/login/code", json={"second_step_pass": pass_, "code": _code(db_session, offset=1)}
    )
    assert stale.status_code == 400 and stale.json()["detail"] == two_step.PASS_EXPIRED
    from app.common.auth_jwt import AuthJWT

    access = AuthJWT().create_access_token(subject=NAME)
    forged = client.post("/auth/login/code", json={"second_step_pass": access, "code": "123456"})
    assert forged.status_code == 400 and forged.json()["detail"] == two_step.PASS_EXPIRED


def test_guessing_stops_after_five_wrong_codes(client, db_session, tess):
    _turn_on(client, db_session, tess)
    pass_ = _login(client).json()["second_step_pass"]
    for _ in range(4):  # confirming used one try
        wrong = client.post("/auth/login/code", json={"second_step_pass": pass_, "code": "000000"})
        assert wrong.status_code == 400
    right = client.post(
        "/auth/login/code", json={"second_step_pass": pass_, "code": _code(db_session, offset=1)}
    )
    assert right.status_code == 429 and right.json()["detail"] == two_step.TOO_MANY


# ── Changing it ───────────────────────────────────────────────────────────


def test_turning_it_off_or_new_backup_codes_need_password_and_code(client, db_session, tess):
    _, codes = _turn_on(client, db_session, tess)
    no_code = {"password": PASSWORD, "code": "000000"}
    assert client.post("/auth/two-step/off", json=no_code, headers=tess).status_code == 400
    bad_pw = {"password": "nope", "code": codes[0]}
    assert client.post("/auth/two-step/backup-codes", json=bad_pw, headers=tess).status_code == 400

    fresh = client.post(
        "/auth/two-step/backup-codes", json={"password": PASSWORD, "code": codes[1]}, headers=tess
    ).json()["codes"]
    assert not set(fresh) & set(codes)
    off = client.post(
        "/auth/two-step/off", json={"password": PASSWORD, "code": fresh[0]}, headers=tess
    )
    assert off.status_code == 200
    assert client.get("/auth/two-step", headers=tess).json() == {
        "on": False,
        "backup_codes_left": 0,
        "required": False,
    }
    assert _login(client).json()["access_token"]


# ── Admins ────────────────────────────────────────────────────────────────


def test_admin_tools_stay_closed_until_two_step_is_on(client, db_session, create_user, auth_header):
    admin = create_user(username=NAME, password=PASSWORD, is_admin=True)
    admin.two_step_on_at = None
    db_session.commit()
    headers = auth_header(NAME)
    closed = client.get("/widgets/pending", headers=headers)
    assert closed.status_code == 403
    assert "two-step" in closed.json()["detail"]
    assert client.get("/auth/two-step", headers=headers).json()["required"] is True

    _turn_on(client, db_session, headers)
    assert client.get("/widgets/pending", headers=headers).status_code == 200


def test_every_admin_check_goes_through_require_admin():
    """A route that checks is_admin itself would skip the two-step rule."""
    import pathlib
    import re

    roots = [pathlib.Path("app")]  # the private package checks its own
    pattern = re.compile(r"if not [a-z_]+\.is_admin\b")
    offenders = [
        f"{path}:{n}"
        for root in roots
        for path in root.rglob("*.py")
        for n, line in enumerate(path.read_text().splitlines(), 1)
        if pattern.search(line) and path.name not in {"deps.py"}
    ]
    assert offenders == []


def test_the_admin_secret_only_makes_the_first_admin(client, create_user, auth_header, monkeypatch):
    monkeypatch.setenv("ADMIN_SECRET", "s3cret-for-tests")
    create_user(username="first")
    create_user(username="second")
    made = client.post(
        "/auth/promote-admin", json={"secret": "s3cret-for-tests"}, headers=auth_header("first")
    )
    assert made.status_code == 200
    again = client.post(
        "/auth/promote-admin", json={"secret": "s3cret-for-tests"}, headers=auth_header("second")
    )
    assert again.status_code == 403 and "first one" in again.json()["detail"]
