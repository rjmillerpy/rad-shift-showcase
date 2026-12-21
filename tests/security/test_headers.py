"""Security headers on every API response, and the CSP violation reports."""

import json
import logging

import pytest

from app.security.headers import API_CSP
from tests.widgets._view_helpers import _make_approved_widget

EXPECTED = {
    "strict-transport-security": "max-age=31536000",
    "x-content-type-options": "nosniff",
    "referrer-policy": "strict-origin-when-cross-origin",
    "cross-origin-opener-policy": "same-origin",
    "content-security-policy": API_CSP,
    "x-frame-options": "DENY",
}


def _has_all(response):
    return {k: response.headers.get(k) for k in EXPECTED} == EXPECTED


@pytest.mark.parametrize(
    "path", ["/health", "/posts/", "/no/such/route", "/moderation/transparency"]
)
def test_every_response_carries_the_headers(client, path):
    assert _has_all(client.get(path))


def test_errors_and_refusals_carry_them_too(client, create_user, auth_header):
    create_user(username="someone")
    assert _has_all(client.get("/integrity/clusters", headers=auth_header("someone")))  # 403
    assert _has_all(client.get("/integrity/clusters"))  # 401
    assert _has_all(client.post("/auth/login", json={}))  # 422


def test_a_widget_keeps_its_own_policy_and_can_be_framed(
    client, auth_header, create_user, db_session
):
    widget_id = _make_approved_widget(client, auth_header, create_user, db_session)["id"]
    page = client.get(f"/widgets/{widget_id}/render")
    assert page.status_code == 200
    assert page.headers["content-security-policy"].startswith("frame-ancestors ")
    assert "x-frame-options" not in page.headers
    assert page.headers["x-content-type-options"] == "nosniff"


def test_the_api_docs_are_off_unless_switched_on(client):
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404, path


def test_switched_on_the_docs_can_load_their_scripts(monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import create_app

    monkeypatch.setenv("API_DOCS", "1")
    with TestClient(create_app()) as docs_client:
        page = docs_client.get("/docs")
        assert page.status_code == 200
        assert "content-security-policy" not in page.headers
        assert page.headers["x-content-type-options"] == "nosniff"
        assert docs_client.get("/openapi.json").json()["paths"]


def test_a_cors_preflight_still_works(client):
    pre = client.options(
        "/posts/",
        headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST"},
    )
    assert pre.status_code == 200 and pre.headers["access-control-allow-origin"]


def test_violation_reports_are_logged_without_query_strings(client, caplog):
    report = {
        "csp-report": {
            "document-uri": "http://localhost:3000/settings/account?token=secret",
            "effective-directive": "script-src-elem",
            "blocked-uri": "https://evil.example/x.js?k=1",
            "disposition": "report",
        }
    }
    with caplog.at_level(logging.WARNING, logger="app.security.views"):
        sent = client.post(
            "/security/csp-report",
            content=json.dumps(report),
            headers={"content-type": "application/csp-report"},
        )
    assert sent.status_code == 204
    (record,) = [r for r in caplog.records if r.msg == "security.csp_violation"]
    assert record.page == "http://localhost:3000/settings/account"
    assert record.blocked == "https://evil.example/x.js"
    assert record.directive == "script-src-elem"
    assert "secret" not in caplog.text


def test_reporting_api_batches_are_read_too(client, caplog):
    batch = [
        {
            "type": "csp-violation",
            "body": {
                "effectiveDirective": "img-src",
                "blockedURL": "inline",
                "documentURL": "http://x/",
            },
        },
        {"type": "deprecation", "body": {}},
    ]
    with caplog.at_level(logging.WARNING, logger="app.security.views"):
        sent = client.post(
            "/security/csp-report",
            content=json.dumps(batch),
            headers={"content-type": "application/reports+json"},
        )
    assert sent.status_code == 204
    assert [r.directive for r in caplog.records if r.msg == "security.csp_violation"] == ["img-src"]


@pytest.mark.parametrize("body", [b"not json", b"x" * 20_000, b"{}", b"[1, 2]"])
def test_junk_is_answered_the_same_and_logs_nothing(client, caplog, body):
    with caplog.at_level(logging.WARNING, logger="app.security.views"):
        assert client.post("/security/csp-report", content=body).status_code == 204
    assert not [r for r in caplog.records if r.msg == "security.csp_violation"]


def test_every_html_page_the_site_frames_can_be_framed_by_it(
    client, auth_header, create_user, db_session
):
    """The pages RadShift shows in an iframe, found or not, each carry frame-ancestors."""
    widget_id = _make_approved_widget(client, auth_header, create_user, db_session)["id"]
    pages = [
        f"/widgets/{widget_id}/render",
        f"/widgets/{widget_id}/sandbox",
        "/widgets/999999/render",
        "/widgets/999999/sandbox",
    ]
    for path in pages:
        got = client.get(path, headers=auth_header("author"))
        assert got.headers["content-type"].startswith("text/html"), path
        assert got.headers["content-security-policy"].startswith("frame-ancestors "), path
        assert "x-frame-options" not in got.headers, path
