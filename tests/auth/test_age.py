"""Birthdates: 14+ to join, shown only as a range, set once."""

from datetime import date

import pytest

from app.auth.age import (
    BIRTHDATE_REQUIRED,
    NOT_A_BIRTHDATE,
    TOO_YOUNG,
    age_on,
    age_range,
    birthdate_problem,
    is_adult,
)

TODAY = date(2026, 12, 13)


@pytest.mark.parametrize(
    ("born", "age"),
    [
        (date(2008, 12, 13), 18),
        (date(2008, 12, 14), 17),
        (date(2004, 2, 29), 22),
        (date(2013, 12, 13), 13),
    ],
)
def test_age_counts_birthdays(born, age):
    assert age_on(born, TODAY) == age


def test_problems():
    assert birthdate_problem(date(2014, 1, 1), TODAY) == TOO_YOUNG
    assert birthdate_problem(date(2027, 1, 1), TODAY) == NOT_A_BIRTHDATE
    assert birthdate_problem(date(1890, 1, 1), TODAY) == NOT_A_BIRTHDATE
    assert birthdate_problem(date(2000, 1, 1), TODAY) is None


def test_ranges_and_adulthood():
    assert age_range(date(2010, 1, 1), TODAY) == "14–17"
    assert age_range(date(1999, 6, 1), TODAY) == "25–30"
    assert age_range(date(1950, 1, 1), TODAY) == "66+"
    assert age_range(None) is None
    assert is_adult(date(2008, 12, 13), TODAY) and not is_adult(date(2008, 12, 14), TODAY)


def _signup(client, name, years_old):
    today = date.today()
    born = today.replace(
        year=today.year - years_old, day=min(today.day, 28) if today.month == 2 else today.day
    )
    body = {
        "username": name,
        "password": "password123!A",
        "email": f"{name}@x.com",
        "birthdate": born.isoformat(),
    }
    return client.post("/auth/signup", json=body)


def test_signup_refuses_13_year_olds_and_admits_14_year_olds(client):
    young = _signup(client, "kiddo", 13)
    assert young.status_code == 400 and young.json()["detail"] == TOO_YOUNG
    assert "14" in TOO_YOUNG
    assert _signup(client, "teen", 14).status_code < 400


def test_signup_refuses_a_missing_birthdate(client):
    """The form asks for it, but leaving the form out must not skip the age check."""
    body = {"username": "noage", "password": "password123!A", "email": "n@x.com"}
    resp = client.post("/auth/signup", json=body)
    assert resp.status_code == 400 and resp.json()["detail"] == BIRTHDATE_REQUIRED


def test_birthdate_set_once_and_shown_as_a_range(client, create_user, auth_header):
    create_user(username="ann")
    h = auth_header("ann")
    assert client.get("/profile/me/birthdate", headers=h).json() == {
        "is_set": False,
        "age_range": None,
        "is_adult": False,
    }
    got = client.put("/profile/me/birthdate", json={"birthdate": "1999-06-01"}, headers=h).json()
    assert got["is_set"] and got["is_adult"] and "1999" not in str(got)
    assert (
        client.put("/profile/me/birthdate", json={"birthdate": "1980-01-01"}, headers=h).status_code
        == 409
    )
