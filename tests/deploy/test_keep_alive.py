"""The server keeps idle connections open longer than anything in front of it.

If the load balancer (or any client pool) reuses an idle connection at the
moment the server closes it, that request fails with no response. Uvicorn's
default of 5 s caused 19 of the 20 failures in the 2026-12-21 soak test.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _keep_alive() -> int:
    cmd = next(
        line for line in (ROOT / "Dockerfile").read_text().splitlines() if line.startswith("CMD ")
    )
    match = re.search(r'"--timeout-keep-alive",\s*"(\d+)"', cmd)
    assert match, "the uvicorn command must set --timeout-keep-alive"
    return int(match.group(1))


def _alb_idle_timeout() -> int:
    match = re.search(r"idle_timeout\s*=\s*(\d+)", (ROOT / "infra" / "alb.tf").read_text())
    assert match
    return int(match.group(1))


def test_the_server_outlasts_the_load_balancers_idle_timeout():
    assert _keep_alive() > _alb_idle_timeout()
