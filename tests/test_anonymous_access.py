"""Every endpoint, called with no sign-in, either refuses or is on the public list.

First layer of the authorization regression suite (docs/QUALITY_GATES.md):
a bare anonymous call (placeholder path values, no body) to every documented
endpoint must never fail with a 5xx, and may succeed (2xx) only if the
endpoint is listed in PUBLIC below, on purpose. A new endpoint that answers
anonymous callers fails this test until it is reviewed and listed.

A refusal is 401 or 403. Many endpoints check sign-in inside the function,
which FastAPI reaches only after the request validates, so an endpoint that
answers 422 is called again with a minimal valid request built from its
OpenAPI schema, and must then refuse. A 404 is accepted only for the listed
public pages of one item (the placeholder item doesn't exist). Redirects are
not followed. Routes hidden from the schema are listed in HIDDEN.
"""

import pathlib
import re
from typing import Any
from unittest.mock import patch

from app.trends import service as trends_service

METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")

# Answer anonymous callers on purpose. Keep the reason short.
PUBLIC = {
    ("POST", "/auth/logout"): "signing out needs no session",
    ("GET", "/blog/list"): "public blog",
    ("GET", "/health"): "health check",
    ("GET", "/health/live"): "liveness check",
    ("GET", "/moderation/rules"): "published rules",
    ("GET", "/moderation/transparency"): "transparency log",
    ("GET", "/posts/"): "public feed",
    ("GET", "/posts/algo"): "public feed",
    ("GET", "/posts/chronicle"): "public feed",
    ("GET", "/posts/chronicle/stream"): "public feed",
    ("GET", "/posts/media"): "public feed",
    ("GET", "/posts/random"): "public feed",
    ("GET", "/posts/search/posts"): "public search",
    ("GET", "/posts/search/support-pattern"): "public: the page checks searches before sending",
    ("GET", "/posts/search/users"): "public search",
    ("GET", "/posts/tags"): "public tags",
    ("GET", "/posts/trending"): "public feed",
    ("GET", "/posts/{post_id}/reactions"): "public post detail",
    ("GET", "/posts/{post_id}/replies"): "public post detail",
    ("GET", "/trends/"): "public trends page",
    ("POST", "/trends/refresh"): "Refresh button for everyone; cooldown and per-IP limit",
    ("GET", "/widgets"): "public widget gallery",
    ("GET", "/widgets/sandbox/configs"): "widget sandbox setup",
    ("GET", "/widgets/sdk.js"): "widget SDK script",
    ("GET", "/widgets/templates"): "public widget templates",
    ("POST", "/security/csp-report"): "browsers send CSP reports unsigned",
}
# Public pages of one item: a 404 for the placeholder id means "not found", not refused.
PUBLIC_ITEMS = {
    ("GET", "/blog/slug/{slug}"),
    ("POST", "/blog/{post_id}/view"),
    ("GET", "/moderation/transparency/record/{number}"),
    ("GET", "/notes/posts/{post_id}"),
    ("POST", "/posts/share/{post_id}"),
    ("GET", "/posts/{post_id}"),
    ("GET", "/posts/{post_id}/edits"),
    ("GET", "/posts/{post_id}/why"),
    ("GET", "/profile/{username}"),
    ("GET", "/profile/{username}/canvas"),
    ("GET", "/stories/user/{username}"),
    ("GET", "/widgets/assets/freedoom/{name}"),
    ("GET", "/widgets/{widget_id}"),
    ("GET", "/widgets/{widget_id}/render"),
    ("GET", "/widgets/{widget_id}/reviews"),
    ("GET", "/widgets/{widget_id}/sandbox"),
}
# Signed-out by design: (why, the answers a valid anonymous request may get).
# 400 = the emailed code/token or the details are wrong, as expected for placeholders.
PUBLIC_FORMS: dict[tuple[str, str], tuple[str, set[int]]] = {
    ("POST", "/analytics/moments"): ("anonymous reading analytics (beacon)", {200, 202, 204}),
    ("POST", "/posts/search/posts"): ("public search, words in the body", {200}),
    ("POST", "/posts/search/users"): ("public search, words in the body", {200}),
    ("POST", "/analytics/page-views"): ("anonymous page views (beacon)", {200, 202, 204}),
    ("POST", "/auth/email/confirm"): ("the emailed code is the proof", {400}),
    ("POST", "/auth/forgot-password"): ("signed out by definition", {200}),
    ("POST", "/auth/login"): ("signed out by definition (401 = wrong password)", {401}),
    ("POST", "/auth/login/code"): ("signed out by definition", {400}),
    ("POST", "/auth/reset-password"): ("the emailed token is the proof", {400}),
    ("POST", "/auth/signup"): ("signed out by definition", {400}),
    ("GET", "/auth/verify"): ("the emailed token is the proof", {400}),
    ("GET", "/avatar/preview"): ("avatar preview during sign-up", {200}),
}
# A listed status that is also a refusal must come with this reply, so a new
# sign-in requirement can't pass as "wrong password".
EXPECTED_DETAIL = {("POST", "/auth/login"): "Invalid credentials"}
# Bodies the schema can't describe (read raw, as browsers send beacons).
RAW_BODIES = {
    ("POST", "/analytics/moments"): {"json": {"moments": [{"moment": "read_opened"}]}},
    ("POST", "/analytics/page-views"): {"json": {"paths": ["/lame"]}},
}
# Left out of the OpenAPI document on purpose (found by searching for include_in_schema=False).
HIDDEN = {
    ("GET", "/metrics"): "Prometheus scrape; open like a health check, kept internal by the proxy",
}
REFUSED = {401, 403}
ROOT = pathlib.Path(__file__).resolve().parents[1]


def _resolve(schema: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    while "$ref" in schema:
        schema = spec["components"]["schemas"][schema["$ref"].rsplit("/", 1)[-1]]
    for key in ("anyOf", "oneOf", "allOf"):
        if key in schema:
            options = [o for o in schema[key] if o.get("type") != "null"]
            return _resolve(options[0], spec) if options else {}
    return schema


def _example(schema: dict[str, Any], spec: dict[str, Any]) -> Any:
    """A minimal value that passes validation: required fields only."""
    schema = _resolve(schema, spec)
    if "enum" in schema:
        return schema["enum"][0]
    if "default" in schema and schema["default"] is not None:
        return schema["default"]
    kind = schema.get("type")
    if kind == "object" or "properties" in schema:
        props = schema.get("properties", {})
        return {k: _example(props[k], spec) for k in schema.get("required", []) if k in props}
    if kind == "array":
        return [_example(schema.get("items", {}), spec)] * schema.get("minItems", 0)
    if kind == "integer":
        return max(1, schema.get("minimum", 1))
    if kind == "number":
        return max(1, schema.get("minimum", 1))
    if kind == "boolean":
        return False
    choices = re.fullmatch(r"\^\(([\w|-]+)\)\$", schema.get("pattern", ""))
    if choices:  # ^(a|b|c)$
        return choices.group(1).split("|")[0]
    if schema.get("format") == "email":
        return "anon@example.com"
    if schema.get("format") == "binary":
        return b"x"
    return "x" * max(1, schema.get("minLength", 1))


def _valid_request(spec: dict[str, Any], op: dict[str, Any]) -> dict[str, Any]:
    kwargs: dict[str, Any] = {"params": {}}
    for param in op.get("parameters", []):
        if param.get("in") == "query" and param.get("required"):
            kwargs["params"][param["name"]] = _example(param.get("schema", {}), spec)
    content = op.get("requestBody", {}).get("content", {})
    if "application/json" in content:
        kwargs["json"] = _example(content["application/json"]["schema"], spec)
    else:
        for kind in ("multipart/form-data", "application/x-www-form-urlencoded"):
            if kind in content:
                fields = _example(content[kind]["schema"], spec)
                files = {k: ("f.bin", v) for k, v in fields.items() if isinstance(v, bytes)}
                kwargs["data"] = {k: v for k, v in fields.items() if k not in files}
                if files:
                    kwargs["files"] = files
    return kwargs


def _calls(client):
    spec = client.app.openapi()
    for path, ops in sorted(spec["paths"].items()):
        for method, op in ops.items():
            if method.upper() in METHODS:
                url = re.sub(r"\{[^}]+\}", "1", path)
                yield method.upper(), path, url, lambda op=op: _valid_request(spec, op)


def test_anonymous_callers_are_refused_unless_public(client):
    answered, broken, wrong = {}, {}, {}
    with patch.dict(trends_service._FETCHERS, {}, clear=True):  # no outside calls
        for method, path, url, valid in _calls(client):
            key = (method, path)
            if key in PUBLIC_FORMS:  # the valid request first, whatever the bare one gets
                kwargs = RAW_BODIES.get(key) or valid()
                response = client.request(method, url, follow_redirects=False, **kwargs)
                detail = EXPECTED_DETAIL.get(key)
                if response.status_code not in PUBLIC_FORMS[key][1] or (
                    detail and response.json().get("detail") != detail
                ):
                    wrong[key] = response.status_code
                continue
            status = client.request(method, url, follow_redirects=False).status_code
            if key in PUBLIC_ITEMS:  # public: the placeholder item exists or doesn't
                if not (200 <= status < 300 or status == 404):
                    wrong[key] = status
                continue
            if status == 422:
                status = client.request(method, url, follow_redirects=False, **valid()).status_code
            if status >= 500:
                broken[key] = status
            elif status not in REFUSED:
                answered[key] = status
    assert not broken, f"Server errors for anonymous callers: {broken}"
    assert not wrong, f"Public forms or pages answering other than listed: {wrong}"
    not_public = {k: v for k, v in answered.items() if not (k in PUBLIC and 200 <= v < 300)}
    assert not not_public, f"Answer anonymous callers but aren't listed as public: {not_public}"
    stale = sorted(set(PUBLIC) - set(answered))
    assert not stale, f"On the PUBLIC list but refuse anonymous callers now (remove them): {stale}"


def test_every_route_left_out_of_the_api_document_is_listed():
    found = {}
    for source in [*ROOT.glob("app/**/*.py"), *(ROOT / "packages" / "private").glob("**/*.py")]:
        count = source.read_text().count("include_in_schema=False")
        if count:
            found[source.relative_to(ROOT).as_posix()] = count
    assert found == {"app/metrics/views.py": 1}, f"Hidden routes changed: update HIDDEN: {found}"


def test_no_route_is_registered_for_methods_the_inventory_skips():
    """HEAD, OPTIONS and TRACE aren't inventoried; nothing registers them explicitly."""
    explicit = re.compile(r"@\w+\.(head|options|trace|api_route)\(")
    found = [
        source.relative_to(ROOT).as_posix()
        for source in [*ROOT.glob("app/**/*.py"), *(ROOT / "packages" / "private").glob("**/*.py")]
        if explicit.search(source.read_text())
    ]
    assert not found, f"Routes for HEAD/OPTIONS/TRACE or any method: inventory them: {found}"


def test_hidden_routes_answer_as_listed(client):
    for method, path in HIDDEN:
        assert client.request(method, path, follow_redirects=False).status_code == 200
