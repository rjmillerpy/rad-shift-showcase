"""scripts/ops_alert.py: alerts posted to Sentry's envelope endpoint."""

import io
import json

from scripts import ops_alert

DSN = "https://abc123@o1.ingest.example.io/4567"


def test_the_dsn_becomes_the_envelope_address_and_key():
    url, auth = ops_alert.envelope_url_and_auth(DSN)
    assert url == "https://o1.ingest.example.io/api/4567/envelope/"
    assert "sentry_key=abc123" in auth and "sentry_version=7" in auth


def test_an_alert_is_one_event_grouped_by_its_check():
    body = ops_alert.build_envelope(
        "RadShift api is down", "uptime-api", "error", {"check": "api"}, 1.0
    )
    header, item, event = (json.loads(line) for line in body.decode().splitlines())
    assert item["type"] == "event" and event["event_id"] == header["event_id"]
    assert event["message"]["formatted"] == "RadShift api is down"
    assert event["fingerprint"] == ["radshift-ops", "uptime-api", "error"]
    assert event["server_name"] == "radshift-ops"  # not this machine's name


class Reply(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_sending_posts_once_and_reports_acceptance():
    sent = []

    def opener(request, timeout):
        sent.append(request)
        return Reply()

    assert ops_alert.send("x", key="k", dsn=DSN, opener=opener)
    (request,) = sent
    assert request.full_url.endswith("/api/4567/envelope/")
    assert request.headers["Content-type"] == "application/x-sentry-envelope"


def test_no_dsn_or_a_failure_never_raises():
    assert ops_alert.send("x", key="k", dsn="") is False
    assert ops_alert.send("x", key="k", dsn="not a dsn") is False

    def broken(request, timeout):
        raise OSError("network down")

    assert ops_alert.send("x", key="k", dsn=DSN, opener=broken) is False
