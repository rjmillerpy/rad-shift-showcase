"""Fixtures for the end-to-end suite.

These tests run against the live stack started by e2e/run.sh: a real browser
talks to Next.js on :3000, which (from the browser) calls the API on :5000,
which writes to Postgres (published on :5433). Nothing is mocked.
"""

import uuid
from collections.abc import Callable, Iterator

import httpx
import pytest
from playwright.sync_api import Browser, Page
from playwright.sync_api import Error as PlaywrightError

from e2e import js_coverage
from e2e.helpers import API_URL, TLS_CA, tls_verify, verification_token_for

# The catalog JavaScript's line counts for this run (e2e/js_coverage.py).
_JS_HITS: dict[str, js_coverage.Hits] = {}


@pytest.fixture
def new_user() -> dict:
    """Credentials for a user that doesn't exist yet (unique per test)."""
    suffix = uuid.uuid4().hex[:10]
    return {
        "username": f"e2e_{suffix}",
        "email": f"e2e_{suffix}@example.com",
        "password": f"pw-{uuid.uuid4().hex}",
        "birthdate": "1990-05-17",
    }


@pytest.fixture
def api() -> httpx.Client:
    # In TLS mode, verify against Caddy's local CA, never skip verification.
    with httpx.Client(base_url=API_URL, timeout=15, verify=tls_verify()) as client:
        yield client


@pytest.fixture
def verified_user(api: httpx.Client, new_user: dict) -> dict:
    """A signed-up, email-verified user created through the API (not the UI).

    For tests whose subject is something other than signup itself.
    """
    api.post("/auth/signup", json=new_user).raise_for_status()
    token = verification_token_for(new_user["username"])
    api.get("/auth/verify", params={"token": token}).raise_for_status()
    login = api.post(
        "/auth/login",
        json={"username": new_user["username"], "password": new_user["password"]},
    )
    login.raise_for_status()
    api.cookies.clear()  # the next login through `api` must not replace this one
    return {**new_user, "access_token": login.json()["access_token"]}


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args: dict) -> dict:
    """In TLS mode the browser accepts Caddy's local certificates.

    Chromium only trusts roots from an NSS database, so the browser skips the
    check instead; the API tests verify the certificate properly.
    """
    return {**browser_context_args, "ignore_https_errors": bool(TLS_CA)}


@pytest.fixture(autouse=True)
def js_coverage_of_page(request: pytest.FixtureRequest):
    """With RADSHIFT_JS_COVERAGE set, records which catalog JavaScript lines the page ran."""
    if js_coverage.report_path() is None or "page" not in request.fixturenames:
        yield
        return
    page = request.getfixturevalue("page")
    cdp = page.context.new_cdp_session(page)
    cdp.send("Debugger.enable")  # needed to read each script's text back
    cdp.send("Profiler.enable")
    cdp.send("Profiler.startPreciseCoverage", {"callCount": True, "detailed": True})
    yield
    taken = cdp.send("Profiler.takePreciseCoverage")["result"]
    scripts = []
    for entry in taken:
        try:
            text = cdp.send("Debugger.getScriptSource", {"scriptId": entry["scriptId"]})
        except PlaywrightError:  # a script the page has already dropped
            continue
        scripts.append((text["scriptSource"], entry["functions"]))
    js_coverage.collect(_JS_HITS, js_coverage.source_files(), scripts)
    cdp.detach()


def pytest_sessionfinish(session: pytest.Session) -> None:
    path = js_coverage.report_path()
    if path is None:
        return
    totals = js_coverage.unrun(js_coverage.source_files())
    for file, hits in _JS_HITS.items():
        js_coverage.merge(totals, file, hits)
    path.write_text(js_coverage.to_lcov(totals))


@pytest.fixture
def person(
    api: httpx.Client, browser: Browser, browser_context_args: dict
) -> Iterator[Callable[[], tuple[str, str, Page]]]:
    """Make people: each a new verified account, logged in to a browser of its own."""
    contexts = []

    def make() -> tuple[str, str, Page]:
        name = f"e2e_{uuid.uuid4().hex[:10]}"
        login = {"username": name, "password": f"pw-{uuid.uuid4().hex}"}
        signup = {**login, "email": f"{name}@example.com", "birthdate": "1990-05-17"}
        api.post("/auth/signup", json=signup).raise_for_status()
        verify = {"token": verification_token_for(name)}
        api.get("/auth/verify", params=verify).raise_for_status()
        token = api.post("/auth/login", json=login).raise_for_status().json()["access_token"]
        api.cookies.clear()  # the next person's login must not replace this one's
        context = browser.new_context(**browser_context_args)
        contexts.append(context)
        page = context.new_page()
        page.goto("/login")
        page.evaluate("token => localStorage.setItem('token', token)", token)
        return name, token, page

    yield make
    for context in contexts:
        context.close()
