"""The profile canvas cleaner and its locked-down document.

The attack list is the threat model in code: each line is something a
profile page has been used for on some site, and the test says what's left.
"""

import base64
import hashlib
import re

import pytest

from app.profile.canvas import (
    DOCUMENT_POLICY,
    SANDBOX_FLAGS,
    canvas_document,
    clean_html,
    contain_css,
    served_policy,
)
from app.widgets.size_reporter import SIZE_REPORTER_JS

ATTACKS = [
    # Scripts and script-running attributes (Samy worm and friends).
    ("<script>steal()</script>", "<script"),
    ("<img src=x onerror=steal()>", "onerror"),
    ("<div onmouseover=steal()>x</div>", "onmouseover"),
    ("<svg onload=steal()></svg>", "<svg"),
    ('<a href="javascript:steal()">x</a>', "javascript:"),
    ('<a href="  JaVaScRiPt:steal()">x</a>', "script:"),
    ('<a href="data:text/html,<script>steal()</script>">x</a>', "data:text/html"),
    ('<img src="data:text/html,x">', "data:text/html"),
    # Things that load or submit elsewhere.
    ('<form action="https://evil.test"><input name="password"></form>', "<form"),
    ('<form><input type="password"></form>', "<input"),
    ('<iframe src="https://evil.test"></iframe>', "<iframe"),
    ('<object data="https://evil.test/x.swf"></object>', "<object"),
    ('<embed src="https://evil.test/x.swf">', "<embed"),
    ('<meta http-equiv="refresh" content="0;url=https://evil.test">', "<meta"),
    ('<base href="https://evil.test/">', "<base"),
    ('<link rel="stylesheet" href="https://evil.test/x.css">', "<link"),
    # CSS smuggled into the HTML (it belongs in the CSS box, which is contained).
    ("<style>body{background:url(https://evil.test/t.gif)}</style>", "<style"),
    # Comments can hide conditional or parser-confusing markup.
    ("<!--[if IE]><script>steal()</script><![endif]-->", "<!--"),
]


@pytest.mark.parametrize(("source", "gone"), ATTACKS)
def test_attacks_are_cleaned_out(source, gone):
    assert gone.lower() not in clean_html(source).lower()


def test_ordinary_decoration_survives():
    source = (
        '<marquee scrollamount="3" direction="right">hi</marquee>'
        '<font color="hotpink" size="5">big</font>'
        '<details open><summary>more</summary><p class="x" style="color:red">y</p></details>'
        '<table><tr><td colspan="2">cell</td></tr></table>'
    )
    # Only tidied: a bare attribute gets a value, a table gets its <tbody>.
    expected = (
        source.replace("<details open>", '<details open="">')
        .replace("<table><tr>", "<table><tbody><tr>")
        .replace("</tr></table>", "</tr></tbody></table>")
    )
    assert clean_html(source) == expected


def test_links_open_in_a_new_tab_marked_as_user_content():
    cleaned = clean_html('<a href="https://example.com" target="_self" rel="opener">x</a>')
    assert 'href="https://example.com"' in cleaned
    assert 'target="_blank"' in cleaned
    assert 'rel="noopener noreferrer nofollow ugc"' in cleaned


@pytest.mark.parametrize(
    ("src", "kept"),
    [
        ("data:image/png;base64,iVBORw0KGgo=", True),
        ("https://radshift-bucket.s3.amazonaws.com/a.png", True),  # the policy narrows hosts
        ("data:image/svg+xml;base64,PHN2Zz4=", False),  # SVG can carry script
        ("javascript:x", False),
        ("//evil.test/t.gif", False),
    ],
)
def test_image_sources(src, kept):
    assert (f'src="{src}"' in clean_html(f'<img src="{src}">')) is kept


def test_css_cannot_close_its_style_element():
    contained = contain_css("p{color:red}</style><script>steal()</script>")
    assert "<" not in contained
    document = canvas_document("", "p{color:red}</StYlE><script>steal()</script>")
    assert document.count("<script>") == 1  # only the height reporter


def test_the_document_carries_its_policy_before_any_user_code():
    document = canvas_document("<p>hi</p>", "p{color:red}")
    head = document[: document.index("</head>")]
    assert head.index("Content-Security-Policy") < head.index("p{color:red}")
    assert "<p>hi</p>" in document[document.index("<body>") :]


def test_the_only_script_allowed_is_the_height_reporter():
    digest = base64.b64encode(hashlib.sha256(SIZE_REPORTER_JS.encode()).digest()).decode()
    assert f"script-src 'sha256-{digest}'" in DOCUMENT_POLICY
    assert f"<script>{SIZE_REPORTER_JS}</script>" in canvas_document("", "")


def test_nothing_reaches_the_network_but_our_images():
    directives = dict(d.split(" ", 1) for d in DOCUMENT_POLICY.split("; "))
    assert directives["default-src"] == "'none'"
    assert directives["style-src"] == "'unsafe-inline'"
    assert directives["font-src"] == "data:"
    hosts = directives["img-src"].split()
    assert hosts[0] == "data:"
    assert all(re.fullmatch(r"https://[\w.-]+\.s3\.amazonaws\.com/", h) for h in hosts[1:])


def test_served_policy_adds_framing_and_the_sandbox():
    policy = served_policy()
    assert policy.startswith(DOCUMENT_POLICY)
    assert "frame-ancestors " in policy
    assert policy.endswith(f"sandbox {SANDBOX_FLAGS}")
    assert "allow-same-origin" not in SANDBOX_FLAGS


def test_the_height_reporter_hash_is_the_one_the_frontend_allows():
    """rad-shift-frontend src/lib/csp.ts CANVAS_REPORTER_HASH allows this exact
    script in the canvas editor's preview; change both together."""
    from app.profile.canvas import _REPORTER_HASH

    assert _REPORTER_HASH == "LwZqgi78WgfuY6IKjiX/E0Y2rnzcMIkRBTkkLuEC2qM="
