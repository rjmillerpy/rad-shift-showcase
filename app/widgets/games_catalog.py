"""RadShift's games (product roadmap, Phase 4): all original, or traditional card games.

Each is two files in games/: NAME.js, its rules, with no drawing in them (a `rules`
object, so solvers and bots can play the code that ships: e2e/game_bots.js), and
NAME.html, what you see. _common.js has the loop, input and seeded dice.
"""

from pathlib import Path

from .catalog_page import COMMON_CSS, COMMON_JS, catalog_page

_FOLDER = Path(__file__).parent / "games"
_CSS = COMMON_CSS + (_FOLDER / "_common.css").read_text()
_JS = COMMON_JS + (_FOLDER / "_common.js").read_text()

_HEIGHT = 560  # pixels; the store page scrolls past it

# file name (also its tag), genre (a tag), title, emoji, description
_GAMES: list[tuple[str, str, str, str, str]] = [
    ("sock", "arcade", "Sock Dash", "\U0001f9e6", "One sock, one washing line, no plan."),
    ("comet", "arcade", "Comet Custodian", "☄️", "Tow space junk around a hungry planet."),
    ("thunder", "arcade", "Tiny Thunder", "⛈️", "You are the weather. Be kind to the town."),
    ("lamplighter", "puzzle", "Lamplighter", "\U0001f506", "Turn mirrors to light every window."),
    ("heist", "puzzle", "Daily Heist", "\U0001f99d", "One room a day, the same for everyone."),
    ("train", "strategy", "Last Train Out", "\U0001f682", "Ten waves, five cars, not much scrap."),
    ("tidepool", "strategy", "Tidepool", "\U0001f980", "Nudge a rock pool into balance."),
    ("garden", "cards", "Knot Garden", "\U0001f33f", "Build a deck and beat ten weeds."),
    ("critters", "battler", "Hedge Critters", "\U0001f98a", "Three critters against eight rivals."),
    ("dungeon", "roguelike", "Doomscroll Dungeon", "\U0001f4f1", "Every post is a room."),
    ("slop", "quiz", "Slop or Not", "\U0001faa3", "Spot the empty writing."),
    ("bakery", "cozy", "Night Bakery", "\U0001f950", "Proof, bake and serve before dawn."),
    ("sewing", "cozy", "Seam Line", "\U0001f9f5", "Sew along the chalk line."),
    ("knitting", "cozy", "Knit From the Chart", "\U0001f9f6", "Read a real knitting chart."),
    ("crochet", "cozy", "In the Round", "\U0001fa9d", "Shape crochet with incs and decs."),
    ("cards", "cards", "Card Parlor", "\U0001f0cf", "Klondike, FreeCell and spider."),
]


def _code(name: str, title: str) -> str:
    rules = (_FOLDER / f"{name}.js").read_text()
    page = (_FOLDER / f"{name}.html").read_text()
    return catalog_page(title, page, css=_CSS, js=_JS + rules)


GAME_WIDGETS: list[dict] = [
    {
        "key": f"game-{name}",
        "title": title,
        "description": description,
        "category": "game",
        "icon_emoji": emoji,
        "tags": ["game", name, genre],
        "default_height": _HEIGHT,
        "code": _code(name, title),
    }
    for name, genre, title, emoji, description in _GAMES
]
