"""Reading settings: where feeds stop, and the reading view."""

from sqlalchemy.orm import Session

from app.auth.models import User
from tests.helpers import setup_user

URL = "/profile/me/reading-settings"


def test_a_new_account_stops_after_20_with_the_reading_view_off(client):
    headers = setup_user(client, "read_new")
    assert client.get(URL, headers=headers).json() == {"stop_after": 20, "reading_view": False}


def test_each_choice_is_saved_and_one_half_keeps_the_other(client):
    headers = setup_user(client, "read_choice")
    for choice in (15, 30, 0, 20):
        assert (
            client.put(URL, json={"stop_after": choice}, headers=headers).json()["stop_after"]
            == choice
        )
    res = client.put(URL, json={"reading_view": True}, headers=headers)
    assert res.json() == {"stop_after": 20, "reading_view": True}
    assert client.put(URL, json={"stop_after": None}, headers=headers).json()["stop_after"] == 20


def test_other_numbers_are_refused(client):
    headers = setup_user(client, "read_bad")
    for bad in (5, 21, -1, "lots"):
        assert client.put(URL, json={"stop_after": bad}, headers=headers).status_code == 422
    assert client.put(URL, json={"reading_view": "yes please"}, headers=headers).status_code == 422


def test_a_stored_value_no_longer_offered_reads_back_as_the_default(client, db_session: Session):
    headers = setup_user(client, "read_old")
    user = db_session.query(User).filter_by(username="read_old").one()
    user.reading_settings = {"stop_after": 50, "reading_view": "on"}
    db_session.commit()
    assert client.get(URL, headers=headers).json() == {"stop_after": 20, "reading_view": False}


def test_reading_settings_are_private_to_the_account(client):
    assert client.get(URL).status_code == 401
    assert client.put(URL, json={"stop_after": 15}).status_code == 401
