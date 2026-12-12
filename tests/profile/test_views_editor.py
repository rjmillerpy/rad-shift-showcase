"""The profile page editor's endpoints: theme, banner and Top Friends."""

from unittest.mock import patch

import pytest

from app.profile.constants import MAX_TOP_FRIENDS
from tests.helpers import real_image

THEME = {
    "background": "#1b1030",
    "card": "#fff8ee",
    "text": "#2a1d12",
    "accent": "#a3341c",
    "font": "typewriter",
}


@pytest.fixture()
def alice(create_user, auth_header):
    create_user(username="alice")
    return auth_header("alice")


class TestTheme:
    def test_starts_with_the_default_look(self, client, alice):
        assert client.get("/profile/me/theme", headers=alice).json() == {"theme": None}

    def test_saved_theme_shows_on_the_profile(self, client, alice):
        resp = client.put("/profile/me/theme", json={"theme": THEME}, headers=alice)
        assert resp.json() == {"theme": THEME}
        assert client.get("/profile/alice").json()["theme"] == THEME

    def test_null_goes_back_to_the_default(self, client, alice):
        client.put("/profile/me/theme", json={"theme": THEME}, headers=alice)
        client.put("/profile/me/theme", json={"theme": None}, headers=alice)
        assert client.get("/profile/alice").json()["theme"] is None

    def test_font_defaults_to_the_system_font(self, client, alice):
        theme = {key: value for key, value in THEME.items() if key != "font"}
        resp = client.put("/profile/me/theme", json={"theme": theme}, headers=alice)
        assert resp.json()["theme"]["font"] == "system"

    @pytest.mark.parametrize(
        "change",
        [
            {"text": "#fff0e0"},  # unreadable on the card
            {"accent": "#fff0e0"},  # links you can't see
            {"card": "red"},  # names aren't hex
            {"card": "#fff"},  # nor is shorthand
            {"text": "#000000; background:url(x)"},  # nor CSS
            {"font": "Comic Sans"},  # only the listed fonts
            {"css": "body{display:none}"},  # no other keys
        ],
    )
    def test_refuses_unreadable_or_unsafe_themes(self, client, alice, change):
        resp = client.put("/profile/me/theme", json={"theme": {**THEME, **change}}, headers=alice)
        assert resp.status_code == 422
        assert client.get("/profile/me/theme", headers=alice).json() == {"theme": None}

    def test_a_stored_theme_that_no_longer_passes_shows_the_default(
        self, client, alice, db_session
    ):
        from app.auth.models import User

        user = db_session.query(User).filter_by(username="alice").one()
        user.profile_theme = {**THEME, "text": "#fff8ee"}
        db_session.commit()
        assert client.get("/profile/alice").json()["theme"] is None

    def test_needs_a_login(self, client):
        assert client.put("/profile/me/theme", json={"theme": THEME}).status_code == 401


class TestBanner:
    def _upload(self, client, headers, name="banner.jpg"):
        return client.post(
            "/profile/me/upload-banner",
            files={"file": (name, real_image(), "image/jpeg")},
            headers=headers,
        )

    def test_upload_shows_on_the_profile(self, client, alice):
        resp = self._upload(client, alice)
        assert resp.status_code == 200
        url = resp.json()["url"]
        assert "profile_banners/alice_" in url
        assert client.get("/profile/alice").json()["banner_url"] == url

    def test_remove(self, client, alice):
        self._upload(client, alice)
        assert client.delete("/profile/me/banner", headers=alice).status_code == 200
        assert client.get("/profile/alice").json()["banner_url"] is None

    @pytest.mark.parametrize("name", ["banner.svg", "banner.html", "banner"])
    def test_refuses_other_file_types(self, client, alice, name):
        resp = self._upload(client, alice, name)
        assert resp.status_code == 400
        assert "File type not allowed" in resp.json()["detail"]

    def test_refuses_a_file_that_isnt_an_image(self, client, alice):
        resp = client.post(
            "/profile/me/upload-banner",
            files={"file": ("banner.png", b"not an image", "image/png")},
            headers=alice,
        )
        assert (resp.status_code, resp.json()["detail"]) == (400, "File is not a readable image")

    def test_empty_filename(self, client, alice):
        resp = client.post(
            "/profile/me/upload-banner",
            files={"file": ("", real_image(), "image/jpeg")},
            headers=alice,
        )
        assert resp.status_code in (400, 422)

    def test_storage_failure_keeps_the_old_banner(self, client, alice):
        first = self._upload(client, alice).json()["url"]
        with patch("app.profile.service.upload_fileobj_to_s3", side_effect=OSError("S3 down")):
            resp = self._upload(client, alice)
        assert (resp.status_code, resp.json()["detail"]) == (500, "File upload failed")
        assert client.get("/profile/alice").json()["banner_url"] == first

    def test_needs_a_login(self, client):
        assert client.delete("/profile/me/banner").status_code == 401


class TestTopFriends:
    @pytest.fixture()
    def friends(self, create_user, db_session, alice):
        from app.auth.models import User

        followed = [create_user(username=name) for name in ("bob", "carol")]
        me = db_session.query(User).filter_by(username="alice").one()
        me.followed.extend(followed)
        create_user(username="erin")
        db_session.commit()
        return alice

    def test_save_and_show_in_order(self, client, friends):
        resp = client.put(
            "/profile/me/top-friends", json={"usernames": ["carol", "bob"]}, headers=friends
        )
        expected = [
            {
                "username": name,
                "profile_picture_url": None,
                "streak_days": 0,
                "streak_at_risk": False,
            }
            for name in ("carol", "bob")
        ]
        assert resp.json() == {"top_friends": expected}
        assert client.get("/profile/me/top-friends", headers=friends).json() == resp.json()
        assert client.get("/profile/alice").json()["top_friends"] == expected

    def test_a_stranger_is_refused_by_name(self, client, friends):
        resp = client.put(
            "/profile/me/top-friends", json={"usernames": ["bob", "erin"]}, headers=friends
        )
        assert resp.status_code == 400
        assert resp.json()["detail"] == "Top Friends must be people you follow: erin"

    def test_at_most_eight(self, client, friends):
        names = [f"user{i}" for i in range(MAX_TOP_FRIENDS + 1)]
        resp = client.put("/profile/me/top-friends", json={"usernames": names}, headers=friends)
        assert resp.status_code == 422

    def test_profiles_without_any(self, client, friends):
        assert client.get("/profile/bob").json()["top_friends"] == []

    def test_needs_a_login(self, client):
        assert client.get("/profile/me/top-friends").status_code == 401
