"""The Soft Touch look (material and colour theme) saved on the account."""

from sqlalchemy.orm import Session

from app.auth.models import User
from tests.helpers import setup_user

URL = "/profile/me/appearance-settings"


def test_a_new_account_follows_the_device(client):
    headers = setup_user(client, "look_new")
    res = client.get(URL, headers=headers)
    assert res.status_code == 200
    assert res.json() == {"material": None, "theme": None}


def test_a_saved_look_is_read_back_on_another_visit(client):
    headers = setup_user(client, "look_saved")
    assert (
        client.put(URL, json={"material": "walnut", "theme": "oat"}, headers=headers).status_code
        == 200
    )
    assert client.get(URL, headers=headers).json() == {"material": "walnut", "theme": "oat"}


def test_saving_one_half_keeps_the_other(client):
    headers = setup_user(client, "look_half")
    client.put(URL, json={"material": "felt", "theme": "teal"}, headers=headers)
    res = client.put(URL, json={"theme": "lilac"}, headers=headers)
    assert res.json() == {"material": "felt", "theme": "lilac"}


def test_null_goes_back_to_following_the_device(client):
    headers = setup_user(client, "look_reset")
    client.put(URL, json={"material": "marble", "theme": "plum"}, headers=headers)
    res = client.put(URL, json={"material": None}, headers=headers)
    assert res.json() == {"material": None, "theme": "plum"}


def test_an_unknown_material_or_theme_is_refused(client):
    headers = setup_user(client, "look_unknown")
    assert client.put(URL, json={"material": "gunmetal"}, headers=headers).status_code == 422
    assert client.put(URL, json={"theme": "<style>"}, headers=headers).status_code == 422
    assert client.get(URL, headers=headers).json() == {"material": None, "theme": None}


def test_a_retired_material_already_saved_reads_back_as_following_the_device(
    client, db_session: Session
):
    headers = setup_user(client, "look_retired")
    user = db_session.query(User).filter_by(username="look_retired").one()
    user.appearance_settings = {"material": "gunmetal", "theme": "oat"}
    db_session.commit()
    assert client.get(URL, headers=headers).json() == {"material": None, "theme": "oat"}


def test_the_look_is_private_to_the_account(client):
    assert client.get(URL).status_code == 401
    assert client.put(URL, json={"material": "felt"}).status_code == 401


def test_the_white_theme_can_be_saved(client, create_user, auth_header):
    create_user(username="mason")
    headers = auth_header("mason")
    look = {"material": "marble", "theme": "white"}
    assert client.put(URL, json=look, headers=headers).status_code == 200
    assert client.get(URL, headers=headers).json() == look
