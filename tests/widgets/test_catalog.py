"""RadShift's own widgets in the store (app/widgets/catalog.py)."""

import pytest

from app.auth.constants import USERNAME_PATTERN
from app.auth.models import User
from app.widgets import catalog
from app.widgets.catalog import CATALOG, CATALOG_USERNAME, MANUAL_REVIEW, publish_catalog
from app.widgets.models import Widget


def _widget(db, title="Word of the Day"):
    return db.query(Widget).filter_by(title=title).one()


def test_the_widgets_are_in_the_store_and_render(client, db_session):
    assert publish_catalog(db_session) == len(CATALOG)
    listed = client.get("/widgets", params={"limit": 100}).json()["widgets"]
    automatic = {e["title"] for e in CATALOG if not e.get(MANUAL_REVIEW)}
    assert {w["title"] for w in listed} == automatic
    page = client.get(f"/widgets/{listed[0]['id']}/render")
    assert page.status_code == 200 and "data-ready" in page.text


def test_publishing_again_changes_nothing(db_session):
    publish_catalog(db_session)
    assert publish_catalog(db_session) == 0
    assert db_session.query(Widget).count() == len(CATALOG)
    assert db_session.query(User).filter_by(username=CATALOG_USERNAME).count() == 1


def test_a_changed_widget_is_updated_in_place(db_session):
    publish_catalog(db_session)
    widget = _widget(db_session)
    widget.code, widget.install_count, widget_id = "<p>old</p>", 7, widget.id
    db_session.commit()
    assert publish_catalog(db_session) == 1
    widget = _widget(db_session)
    assert (widget.id, widget.install_count) == (widget_id, 7)
    assert "old" not in widget.code and "old" not in widget.html_output[:40]


def test_an_admins_suspension_stands(db_session, create_user):
    publish_catalog(db_session)
    widget = _widget(db_session)
    widget.status, widget.code = "suspended", "<p>old</p>"
    widget.reviewed_by = create_user(username="admin", is_admin=True).id
    db_session.commit()
    publish_catalog(db_session)
    assert _widget(db_session).status == "suspended"


def test_one_that_fails_the_scan_isnt_published_until_fixed(client, db_session, monkeypatch):
    good = CATALOG[0]
    monkeypatch.setattr(catalog, "CATALOG", [{**good, "code": "<script>eval(x)</script>"}])
    publish_catalog(db_session)
    assert client.get("/widgets").json()["widgets"] == []
    monkeypatch.setattr(catalog, "CATALOG", [good])
    publish_catalog(db_session)
    assert len(client.get("/widgets").json()["widgets"]) == 1


FLAGGED = '<script>document.createElement("script")</script>'


def test_one_with_anything_flagged_waits_for_an_admin(client, db_session, monkeypatch):
    monkeypatch.setattr(catalog, "CATALOG", [{**CATALOG[0], "code": FLAGGED}])
    publish_catalog(db_session)
    assert client.get("/widgets").json()["widgets"] == []
    assert _widget(db_session, CATALOG[0]["title"]).status == "submitted"


def test_an_approved_one_whose_new_version_is_flagged_goes_back_to_review(
    client, db_session, create_user, monkeypatch
):
    publish_catalog(db_session)
    widget = _widget(db_session, CATALOG[0]["title"])
    widget.reviewed_by = create_user(username="admin", is_admin=True).id
    db_session.commit()
    monkeypatch.setattr(catalog, "CATALOG", [{**CATALOG[0], "code": FLAGGED}])
    publish_catalog(db_session)
    assert _widget(db_session, CATALOG[0]["title"]).status == "submitted"


MANUAL = next(e for e in CATALOG if e.get(MANUAL_REVIEW))


def test_one_marked_for_manual_review_waits_for_an_admin_though_the_scan_passes(client, db_session):
    publish_catalog(db_session)
    widget = _widget(db_session, MANUAL["title"])
    assert (widget.status, widget.scan_passed) == ("submitted", True)
    assert MANUAL["title"] not in {
        w["title"] for w in client.get("/widgets", params={"limit": 100}).json()["widgets"]
    }


def test_an_admins_approval_of_it_stands_until_it_changes(db_session, create_user, monkeypatch):
    publish_catalog(db_session)
    widget = _widget(db_session, MANUAL["title"])
    widget.status, widget.reviewed_by = "approved", create_user(username="admin", is_admin=True).id
    db_session.commit()
    publish_catalog(db_session)
    assert _widget(db_session, MANUAL["title"]).status == "approved"
    monkeypatch.setattr(catalog, "CATALOG", [{**MANUAL, "code": MANUAL["code"] + "<!-- v2 -->"}])
    publish_catalog(db_session)
    assert _widget(db_session, MANUAL["title"]).status == "submitted"


def test_an_admins_rejection_of_it_stands(db_session, create_user, monkeypatch):
    publish_catalog(db_session)
    widget = _widget(db_session, MANUAL["title"])
    widget.status, widget.reviewed_by = "rejected", create_user(username="admin", is_admin=True).id
    db_session.commit()
    monkeypatch.setattr(catalog, "CATALOG", [{**MANUAL, "code": MANUAL["code"] + "<!-- v2 -->"}])
    publish_catalog(db_session)
    assert _widget(db_session, MANUAL["title"]).status == "rejected"


def test_nobody_can_sign_up_as_the_catalog():
    import re

    assert not re.fullmatch(USERNAME_PATTERN, CATALOG_USERNAME)


@pytest.mark.parametrize("entry", CATALOG, ids=lambda e: e["key"])
def test_keys_are_unique(entry):
    assert [e["key"] for e in CATALOG].count(entry["key"]) == 1
