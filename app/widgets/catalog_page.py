"""The page around a catalog widget's HTML fragment (gadgets_catalog.py, games_catalog.py)."""

from html import escape
from pathlib import Path

_GADGETS = Path(__file__).parent / "gadgets"
COMMON_CSS = (_GADGETS / "_common.css").read_text()
COMMON_JS = (_GADGETS / "_common.js").read_text()


def catalog_page(title: str, fragment: str, css: str = COMMON_CSS, js: str = COMMON_JS) -> str:
    """css and js come before the fragment, so its own script can use them."""
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)}</title>
<style>
{css}</style></head>
<body>
<h1>{escape(title)}</h1>
<script>
{js}</script>
<p id="note" role="status"></p>
{fragment}</body></html>"""
