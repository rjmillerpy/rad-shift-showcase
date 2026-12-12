"""Profile canvas endpoints: edit, preview, show and report."""

import pytest

from app.admin.models import Report
from app.profile.canvas import SANDBOX_FLAGS
from app.profile.constants import CANVAS_MAX_CSS_CHARS, CANVAS_MAX_HTML_CHARS

CANVAS = {"html": "<h1 class='hi'>Welcome!</h1><script>x()</script>", "css": "h1{color:hotpink}"}


@pytest.fixture()
def alice(create_user, auth_header):
    create_user(username="alice")
    return auth_header("alice")


@pytest.fixture()
def bob(create_user, auth_header):
    create_user(username="bob")
    return auth_header("bob")


def _save(client, headers, canvas=CANVAS):
    return client.put("/profile/me/canvas", json=canvas, headers=headers)


class TestEditing:
    def test_starts_empty(self, client, alice):
        assert client.get("/profile/me/canvas", headers=alice).json() == {"html": "", "css": ""}

    def test_keeps_the_source_as_written(self, client, alice):
        assert _save(client, alice).json() == CANVAS
        assert client.get("/profile/me/canvas", headers=alice).json() == CANVAS

    def test_blank_removes_it(self, client, alice):
        _save(client, alice)
        _save(client, alice, {"html": "", "css": ""})
        assert client.get("/profile/alice").json()["has_canvas"] is False
        assert client.get("/profile/alice/canvas").status_code == 404

    @pytest.mark.parametrize(
        "canvas",
        [
            {"html": "x" * (CANVAS_MAX_HTML_CHARS + 1)},
            {"css": "x" * (CANVAS_MAX_CSS_CHARS + 1)},
            {"html": "", "js": "alert(1)"},
        ],
    )
    def test_refuses_too_much_or_unknown_fields(self, client, alice, canvas):
        assert _save(client, alice, canvas).status_code == 422

    @pytest.mark.parametrize(
        ("method", "path"),
        [
            ("get", "/profile/me/canvas"),
            ("put", "/profile/me/canvas"),
            ("post", "/profile/me/canvas/preview"),
        ],
    )
    def test_needs_a_login(self, client, method, path):
        assert (
            getattr(client, method)(
                path, **({} if method == "get" else {"json": CANVAS})
            ).status_code
            == 401
        )

    def test_preview_is_the_cleaned_document_and_saves_nothing(self, client, alice):
        document = client.post("/profile/me/canvas/preview", json=CANVAS, headers=alice).json()[
            "document"
        ]
        assert "Welcome!" in document and "x()" not in document
        assert "Content-Security-Policy" in document
        assert client.get("/profile/me/canvas", headers=alice).json() == {"html": "", "css": ""}


class TestShowing:
    def test_profile_says_whether_there_is_one(self, client, alice):
        assert client.get("/profile/alice").json()["has_canvas"] is False
        _save(client, alice, {"html": "", "css": "body{background:black}"})
        assert client.get("/profile/alice").json()["has_canvas"] is True

    def test_served_cleaned_and_locked(self, client, alice):
        _save(client, alice)
        resp = client.get("/profile/alice/canvas")
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/html")
        assert f"sandbox {SANDBOX_FLAGS}" in resp.headers["content-security-policy"]
        assert "frame-ancestors" in resp.headers["content-security-policy"]
        assert resp.headers["x-content-type-options"] == "nosniff"
        assert "Welcome!" in resp.text and "x()" not in resp.text

    def test_nothing_for_missing_empty_or_banned(self, client, alice, create_user, db_session):
        assert client.get("/profile/nobody/canvas").status_code == 404
        create_user(username="carol")
        assert client.get("/profile/carol/canvas").status_code == 404
        _save(client, alice)
        from app.auth.models import User

        db_session.query(User).filter(User.username == "alice").update({"is_banned": True})
        db_session.commit()
        assert client.get("/profile/alice/canvas").status_code == 404


class TestReporting:
    def _report(self, client, headers, username="alice"):
        return client.post(
            f"/profile/{username}/report-canvas", json={"reason": "scam"}, headers=headers
        )

    def test_a_report_reaches_the_moderators(self, client, alice, bob, db_session):
        _save(client, alice)
        assert self._report(client, bob).json() == {"status": "created", "username": "alice"}
        (report,) = db_session.query(Report).all()
        assert report.target_type == "profile_canvas"

    def test_not_your_own_and_not_an_empty_one(self, client, alice, bob):
        assert self._report(client, bob).json()["detail"] == "Profile layout not found"
        _save(client, alice)
        resp = self._report(client, alice)
        assert (resp.status_code, resp.json()["detail"]) == (
            400,
            "You can't report your own layout",
        )
