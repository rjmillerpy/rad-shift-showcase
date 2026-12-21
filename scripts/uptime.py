"""Is the live site up? Checked every 2 minutes by a systemd timer
(deploy/monitor/), on the machine that runs it.

The site isn't reachable from the internet yet, so an outside uptime service
can't check it; this does, from here. Checks:

  api        GET http://127.0.0.1:5000/health answers 200
  web        GET http://127.0.0.1:3000/api/health answers 200
  containers the database, backend and frontend containers report healthy
  backups    the last backup succeeded and is under 36 hours old
  disk       at least 3 GB free (a full disk stops the database writing)

A check counts as down after 2 failures in a row (one slow answer isn't an
outage). Going down and coming back each send one alert (scripts/ops_alert.py:
Sentry, which emails the owner) and a desktop notification. State lives in
~/.local/state/radshift/uptime.json.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import subprocess  # nosec B404 - fixed argument lists
import sys
import urllib.request
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ops_alert  # noqa: E402

STATE = Path(
    os.environ.get("RADSHIFT_UPTIME_STATE", str(Path.home() / ".local/state/radshift/uptime.json"))
)
BACKUP_STATUS = (
    Path(os.environ.get("RADSHIFT_BACKUP_DIR", str(Path.home() / "radshift-backups" / "auto")))
    / "status.json"
)
API = os.environ.get("RADSHIFT_UPTIME_API", "http://127.0.0.1:5000/health")
WEB = os.environ.get("RADSHIFT_UPTIME_WEB", "http://127.0.0.1:3000/api/health")
CONTAINERS = ("radshift-db-1", "radshift-backend-1", "radshift-frontend-1")
MIN_FREE_BYTES = 3 * 1024**3
MAX_BACKUP_AGE = dt.timedelta(hours=36)
FAILURES_TO_ALERT = 2


def http_ok(url: str) -> str | None:
    try:
        # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected - only API and WEB above, set by whoever runs this machine
        with urllib.request.urlopen(url, timeout=10) as r:  # nosec B310 - fixed local URLs
            return None if r.status == 200 else f"answered {r.status}"
    except Exception as e:  # noqa: BLE001
        return f"no answer ({type(e).__name__})"


def containers_ok() -> str | None:
    done = subprocess.run(  # nosec B603 B607 - fixed list
        ["docker", "inspect", "--format", "{{.Name}} {{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}", *CONTAINERS],
        capture_output=True, text=True, timeout=30, check=False,
    )  # fmt: skip
    bad = [line.lstrip("/") for line in done.stdout.splitlines() if not line.endswith(" healthy")]
    missing = len(CONTAINERS) - len(done.stdout.splitlines())
    if missing:
        bad.append(f"{missing} not found")
    return ", ".join(bad) or None


def backups_ok(now: dt.datetime) -> str | None:
    if not BACKUP_STATUS.exists():
        return "no backup has run"
    run = json.loads(BACKUP_STATUS.read_text()).get("backup") or {}
    if not run.get("ok"):
        return f"last backup failed: {run.get('message', 'unknown')}"
    made = dt.datetime.fromisoformat(run["made_at"])
    if now - made > MAX_BACKUP_AGE:
        return f"last backup is {(now - made).total_seconds() / 3600:.0f} hours old"
    return None


def disk_ok() -> str | None:
    free = shutil.disk_usage("/").free
    return None if free >= MIN_FREE_BYTES else f"only {free / 1024**3:.1f} GB free"


def checks(now: dt.datetime) -> dict[str, Callable[[], str | None]]:
    return {
        "api": lambda: http_ok(API),
        "web": lambda: http_ok(WEB),
        "containers": containers_ok,
        "backups": lambda: backups_ok(now),
        "disk": disk_ok,
    }


def step(previous: dict, results: dict[str, str | None]) -> tuple[dict, list[tuple[str, str, str]]]:
    """New state, and the alerts to send: (check, level, message)."""
    state, alerts = {}, []
    for name, problem in results.items():
        before = previous.get(name, {"failures": 0, "down": False})
        failures = before["failures"] + 1 if problem else 0
        down = failures >= FAILURES_TO_ALERT or (before["down"] and problem is not None)
        if down and not before["down"]:
            alerts.append((name, "error", f"RadShift {name} is down: {problem}"))
        if before["down"] and not down:
            alerts.append((name, "info", f"RadShift {name} is back"))
        state[name] = {"failures": failures, "down": down, "problem": problem}
    return state, alerts


def notify(message: str) -> None:
    if shutil.which("notify-send"):
        subprocess.run(["notify-send", "-u", "critical", "RadShift", message], check=False)  # nosec B603 B607


def main() -> int:
    now = dt.datetime.now(dt.UTC)
    previous = json.loads(STATE.read_text()) if STATE.exists() else {}
    results = {}
    for name, check in checks(now).items():
        try:
            results[name] = check()
        except Exception as e:  # noqa: BLE001 - a broken check is itself a problem
            results[name] = f"check failed: {type(e).__name__}"
    state, alerts = step(previous, results)
    for name, level, message in alerts:
        sent = ops_alert.send(message, key=f"uptime-{name}", level=level, tags={"check": name})
        state[name]["alerted"] = sent
        notify(message)
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps({**state, "checked_at": now.isoformat()}, indent=1))
    print(json.dumps({k: v["problem"] for k, v in state.items()}))
    return 1 if any(v["down"] for v in state.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
