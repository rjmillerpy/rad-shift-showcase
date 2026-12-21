"""scripts/uptime.py: when a check counts as down, and which alerts go out."""

import datetime as dt
import json

from scripts import uptime

UP = {"api": None, "web": None}


def run(*rounds):
    state, sent = {}, []
    for results in rounds:
        state, alerts = uptime.step(state, {**UP, **results})
        sent.append(alerts)
    return state, sent


def test_one_failure_is_not_an_outage():
    state, sent = run({"api": "no answer"}, {})
    assert sent == [[], []] and not state["api"]["down"]


def test_two_in_a_row_alert_once_and_recovery_alerts_once():
    state, sent = run({"api": "no answer"}, {"api": "no answer"}, {"api": "no answer"}, {})
    assert sent[1] == [("api", "error", "RadShift api is down: no answer")]
    assert sent[2] == []  # still down: no repeat
    assert sent[3] == [("api", "info", "RadShift api is back")]
    assert not state["api"]["down"]


def test_checks_are_independent():
    _, sent = run({"web": "answered 502"}, {"web": "answered 502"})
    assert [a[0] for a in sent[1]] == ["web"]


def test_a_stale_or_failed_backup_is_a_problem(tmp_path, monkeypatch):
    status = tmp_path / "status.json"
    monkeypatch.setattr(uptime, "BACKUP_STATUS", status)
    now = dt.datetime(2026, 12, 21, 12, tzinfo=dt.UTC)
    assert uptime.backups_ok(now) == "no backup has run"
    status.write_text(json.dumps({"backup": {"ok": True, "made_at": "2026-12-21T03:30:00+00:00"}}))
    assert uptime.backups_ok(now) is None
    status.write_text(json.dumps({"backup": {"ok": True, "made_at": "2026-12-19T03:30:00+00:00"}}))
    assert uptime.backups_ok(now) == "last backup is 56 hours old"
    status.write_text(json.dumps({"backup": {"ok": False, "message": "pg_dump failed"}}))
    assert uptime.backups_ok(now) == "last backup failed: pg_dump failed"


def test_an_unreachable_address_is_a_problem_not_a_crash():
    assert uptime.http_ok("http://127.0.0.1:9/health").startswith("no answer")
