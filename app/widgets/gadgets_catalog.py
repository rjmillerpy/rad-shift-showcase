"""RadShift's gadgets (product roadmap, Phase 4): one HTML fragment each, in gadgets/.

A fragment gets the shared look (_common.css) and helpers (_common.js) around
it. Web gadgets call only the hosts in security.DATA_HOSTS, from the viewer's
browser, with no key; each names its source as that source's terms ask.
"""

from html import escape
from pathlib import Path

_FOLDER = Path(__file__).parent / "gadgets"
_CSS = (_FOLDER / "_common.css").read_text()
_JS = (_FOLDER / "_common.js").read_text()

_HEIGHT = 480  # pixels; the store page scrolls past it

# file name (also its tag), title, emoji, description
_GADGETS: list[tuple[str, str, str, str]] = [
    ("weather", "Weather", "⛅", "Five days ahead for any city."),
    (
        "market",
        "Market Tracker",
        "\U0001f4c8",
        "Crypto, stocks and indexes, metals, currencies, and things you own, in one list.",
    ),
    ("scores", "Scores", "\U0001f3c6", "The latest games in the league you follow."),
    ("currency", "Currency Converter", "\U0001f4b1", "Convert between 30 or so currencies."),
    ("clock", "World Clock", "\U0001f30d", "The time in the places you care about."),
    ("pomodoro", "Pomodoro Timer", "\U0001f345", "Focus for 25 minutes, rest for 5."),
    ("todo", "To-Do List", "✅", "A short list that remembers."),
    ("countdown", "Countdown", "\U0001f4c5", "Days until the things you're waiting for."),
    ("iss", "ISS Tracker", "\U0001f6f0️", "Where the space station is right now."),
    (
        "quakes",
        "Earthquake Watch",
        "\U0001f30b",
        "The last day's earthquakes, magnitude 4.5 and up.",
    ),
    ("moon", "Moon Phase", "\U0001f319", "Tonight's moon, and when it's next full."),
    ("wheel", "Decision Wheel", "\U0001f3a1", "Can't decide? Spin."),
    ("fortune", "Fortune Ball", "\U0001f52e", "Ask it anything. Trust it with nothing."),
    ("pet", "Pocket Pet", "\U0001f438", "A small green friend who is pleased to see you."),
    ("beats", "Beat Maker", "\U0001f941", "Four sounds, sixteen steps."),
    ("pixels", "Pixel Pad", "\U0001f58d️", "Draw something sixteen pixels wide."),
]


def _page(title: str, fragment: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)}</title>
<style>
{_CSS}</style></head>
<body>
<h1>{escape(title)}</h1>
<script>
{_JS}</script>
<p id="note" role="status"></p>
{fragment}</body></html>"""


GADGET_WIDGETS: list[dict] = [
    {
        "key": f"gadget-{name}",
        "title": title,
        "description": description,
        "category": "tool",
        "icon_emoji": emoji,
        "tags": ["gadget", name],
        "default_height": _HEIGHT,
        "code": _page(title, (_FOLDER / f"{name}.html").read_text()),
    }
    for name, title, emoji, description in _GADGETS
]
