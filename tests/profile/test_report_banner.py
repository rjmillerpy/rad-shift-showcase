"""Reporting someone's profile banner (POST /profile/{username}/report-banner)."""

import pytest

from app.admin.models import Report


@pytest.fixture()
def owner(create_user, db_session):
    user = create_user(username="owner")
    user.banner_url = "https://test-bucket.s3.amazonaws.com/profile_banners/owner.jpg"
    db_session.commit()
    return user


@pytest.fixture()
def reader(create_user, auth_header):
    create_user(username="reader")
    return auth_header("reader")


def _report(client, username, headers, reason="offensive"):
    return client.post(
        f"/profile/{username}/report-banner", json={"reason": reason}, headers=headers
    )


def test_a_report_names_the_banners_owner(client, owner, reader, db_session):
    resp = _report(client, "owner", reader)
    assert resp.json() == {"status": "created", "username": "owner"}
    (report,) = db_session.query(Report).all()
    assert (report.target_type, report.reported_user_id) == ("profile_banner", owner.id)


def test_reporting_again_updates_the_reason(client, owner, reader, db_session):
    _report(client, "owner", reader)
    assert _report(client, "owner", reader, reason="spam").json()["status"] == "updated"
    assert [r.reason for r in db_session.query(Report).all()] == ["spam"]


def test_not_your_own(client, owner, auth_header):
    resp = _report(client, "owner", auth_header("owner"))
    assert (resp.status_code, resp.json()["detail"]) == (400, "You can't report your own banner")


@pytest.mark.parametrize("setup", ["no_banner", "banned", "missing"])
def test_nothing_to_report(client, owner, reader, db_session, setup):
    if setup == "no_banner":
        owner.banner_url = None
    if setup == "banned":
        owner.is_banned = True
    db_session.commit()
    username = "ghost" if setup == "missing" else "owner"
    resp = _report(client, username, reader)
    assert (resp.status_code, resp.json()["detail"]) == (404, "Profile banner not found")


def test_a_picture_report_and_a_banner_report_are_separate(client, owner, reader, db_session):
    owner.profile_picture_url = "https://test-bucket.s3.amazonaws.com/profile/owner.jpg"
    db_session.commit()
    client.post("/profile/owner/report-picture", json={"reason": "a"}, headers=reader)
    _report(client, "owner", reader, reason="b")
    kinds = sorted(r.target_type for r in db_session.query(Report).all())
    assert kinds == ["profile_banner", "profile_picture"]
