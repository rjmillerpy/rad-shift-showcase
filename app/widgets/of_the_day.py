"""The "of the day" widgets: one page, six sets of entries (of_the_day_data.py).

The entry is picked by the viewer's own date, so it changes at their midnight
and everyone sees the same one that day.
"""

import json
from html import escape

from .of_the_day_data import FACTS, JOKES, QUESTIONS, QUOTES, RIDDLES, WORDS, Entry

# str.replace, not str.format: the page is full of JavaScript and CSS braces.
_PAGE = """<!DOCTYPE html>
<html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
  body { font-family: system-ui, sans-serif; margin: 0; padding: 20px; background: #fffdf7; color: #222; }
  h1 { font-size: 13px; margin: 0; letter-spacing: 0.05em; color: #7a5c00; }
  time { font-size: 12px; color: #666; }
  #main { font-size: 22px; line-height: 1.35; margin: 16px 0 10px; }
  #more { color: #444; line-height: 1.4; }
  button { padding: 8px 14px; border: 1px solid #7a5c00; border-radius: 6px; background: #fff; color: #7a5c00; cursor: pointer; }
</style></head>
<body>
<h1>__TITLE__</h1>
<time id="date"></time>
<p id="main"></p>
<button id="reveal" hidden>__REVEAL__</button>
<p id="more" hidden></p>
<script>
  var entries = __ENTRIES__;
  var hides = __HIDES__;
  // Days since 1970 on the viewer's calendar, so the entry changes at their midnight.
  function dayNumber(now) {
    return Math.floor(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()) / 86400000);
  }
  var now = new Date();
  var entry = entries[dayNumber(now) % entries.length];
  var more = document.getElementById("more");
  var reveal = document.getElementById("reveal");
  document.getElementById("date").textContent = now.toLocaleDateString(undefined, { dateStyle: "long" });
  document.getElementById("main").textContent = entry[0];
  more.textContent = entry[1];
  more.hidden = hides;
  reveal.hidden = !hides;
  reveal.addEventListener("click", function () { more.hidden = false; reveal.hidden = true; });
  document.body.setAttribute("data-ready", "yes");
</script>
</body></html>"""


def _page(title: str, entries: list[Entry], reveal: str | None = None) -> str:
    # One entry per line, so the source stays readable (and the scanner agrees).
    # "<\\/": an entry can't close the script element it is written into.
    data = "[\n" + ",\n".join(json.dumps(entry) for entry in entries) + "\n]"
    data = data.replace("</", "<\\/")
    return (
        _PAGE.replace("__TITLE__", escape(title.upper()))
        .replace("__REVEAL__", escape(reveal or ""))
        .replace("__HIDES__", "true" if reveal else "false")
        .replace("__ENTRIES__", data)
    )


def _widget(
    kind: str, emoji: str, description: str, entries: list[Entry], reveal: str | None = None
) -> dict:
    title = f"{kind} of the Day"
    return {
        "key": f"{kind.lower()}-of-the-day",
        "title": title,
        "description": description,
        "category": "tool",
        "icon_emoji": emoji,
        "tags": ["of-the-day", kind.lower()],
        "default_height": 300,
        "code": _page(title, entries, reveal),
    }


OF_THE_DAY_WIDGETS: list[dict] = [
    _widget("Word", "\U0001f4d6", "A new word every day, with what it means.", WORDS),
    _widget("Quote", "\U0001f4ac", "A line from a classic, with where it's from.", QUOTES),
    _widget("Fact", "\U0001f4a1", "One surprising thing to know.", FACTS),
    _widget("Riddle", "\U0001f9e9", "A riddle a day. No peeking.", RIDDLES, "Show the answer"),
    _widget("Joke", "\U0001f602", "One groaner a day.", JOKES, "Go on..."),
    _widget("Question", "❓", "Something to ask your friends.", QUESTIONS),
]
