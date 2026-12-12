"""A profile canvas: a part of the profile drawn with the user's own HTML and CSS.

Code a user writes must never run with the site's powers. On MySpace it did,
and the Samy worm spread to a million profiles in a day. Even CSS on its own,
applied to the real page, can draw a fake login box over it, hide the Report
button, or report every visitor to a tracking server through background
images. So the canvas never touches the profile page itself:

* The HTML is cleaned against an allowlist (nh3): no scripts, forms, frames,
  embeds, meta tags or event handlers. Links open in a new tab, marked ugc.
  Images come only from data: URIs or http(s) URLs, and the policy below
  narrows those to RadShift's own image storage.
* The page is shown in a sandboxed frame with no access to RadShift (an
  opaque origin: no cookies, no storage, no reach into the page around it).
  The site's own controls (name, follow, report) stay outside the frame,
  where nothing in the canvas can cover or fake them.
* The document carries a Content-Security-Policy, in a <meta> tag and, when
  served, as a header too: no network at all except RadShift's images, no
  fonts but embedded ones, and one script, the height reporter, allowed by
  its hash. With nothing fetched, nobody learns who looked at a profile.
"""

import base64
import hashlib
import html as html_lib
import re

import nh3

from app.common.config import Config
from app.common.constants import S3_URL_TEMPLATE
from app.common.s3 import BUCKET_NAME
from app.widgets.size_reporter import SIZE_REPORTER_JS

# Beyond nh3's defaults: layout elements and some old-web fun.
_EXTRA_TAGS = {"section", "main", "font", "marquee", "big", "blink"}
_TAGS = nh3.ALLOWED_TAGS | _EXTRA_TAGS
_GLOBAL_ATTRIBUTES = {"class", "id", "style", "title", "lang", "dir"}
_TAG_ATTRIBUTES: dict[str, set[str]] = {
    "a": {"href"},
    "img": {"src", "alt", "width", "height", "loading"},
    "td": {"colspan", "rowspan", "align", "valign"},
    "th": {"colspan", "rowspan", "align", "valign", "scope"},
    "details": {"open"},
    "font": {"color", "size", "face"},
    "marquee": {"direction", "behavior", "scrollamount", "scrolldelay", "loop"},
    "ol": {"start", "reversed", "type"},
    "time": {"datetime"},
}
_LINK_SCHEMES = ("http://", "https://", "mailto:")
_IMAGE_SOURCE = re.compile(r"^(https?://|data:image/(png|gif|jpeg|webp|avif);base64,)", re.I)

# Every reachable image host, for img-src: RadShift's own uploads only.
_IMAGE_ORIGIN = S3_URL_TEMPLATE.format(bucket=BUCKET_NAME, key="") if BUCKET_NAME else ""
_REPORTER_HASH = base64.b64encode(hashlib.sha256(SIZE_REPORTER_JS.encode()).digest()).decode()
_BASE_CSS = (
    "html,body{margin:0}body{padding:12px;font-family:system-ui,sans-serif;overflow-wrap:anywhere}"
)

DOCUMENT_POLICY = "; ".join(
    [
        "default-src 'none'",
        f"img-src data: {_IMAGE_ORIGIN}".rstrip(),
        "style-src 'unsafe-inline'",
        "font-src data:",
        f"script-src 'sha256-{_REPORTER_HASH}'",
        "base-uri 'none'",
        "form-action 'none'",
    ]
)
# Header-only directives (a <meta> policy ignores them): who may frame the
# canvas, and the sandbox it gets even when opened on its own in a tab.
SANDBOX_FLAGS = "allow-scripts allow-popups allow-popups-to-escape-sandbox"


def served_policy() -> str:
    ancestors = " ".join(Config.ALLOWED_ORIGINS)
    return f"{DOCUMENT_POLICY}; frame-ancestors {ancestors}; sandbox {SANDBOX_FLAGS}"


def _keep_attribute(tag: str, attribute: str, value: str) -> str | None:
    if tag == "a" and attribute == "href":
        return value if value.strip().lower().startswith(_LINK_SCHEMES) else None
    if tag == "img" and attribute == "src":
        return value if _IMAGE_SOURCE.match(value.strip()) else None
    return value


def clean_html(source: str) -> str:
    """The user's HTML with everything that could act, not just look, removed."""
    return nh3.clean(
        source,
        tags=_TAGS,
        attributes={"*": _GLOBAL_ATTRIBUTES, **_TAG_ATTRIBUTES},
        attribute_filter=_keep_attribute,
        url_schemes={"http", "https", "mailto", "data"},
        link_rel="noopener noreferrer nofollow ugc",
        set_tag_attribute_values={"a": {"target": "_blank"}},
        strip_comments=True,
    )


def contain_css(source: str) -> str:
    """The user's CSS, unable to close its <style> element.

    "<" never has to be literal in CSS; as the escape \\3c it still works in
    content strings, and nothing after it can start a tag.
    """
    return source.replace("<", "\\3c ")


def canvas_document(html: str | None, css: str | None) -> str:
    """The complete page shown in a profile's canvas frame."""
    return (
        '<!DOCTYPE html><html><head><meta charset="utf-8">'
        f'<meta http-equiv="Content-Security-Policy" content="{html_lib.escape(DOCUMENT_POLICY)}">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<style>{_BASE_CSS}</style><style>{contain_css(css or '')}</style>"
        f"<script>{SIZE_REPORTER_JS}</script>"
        f"</head><body>{clean_html(html or '')}</body></html>"
    )
