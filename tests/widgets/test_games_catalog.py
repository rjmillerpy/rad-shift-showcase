"""RadShift's games (app/widgets/games_catalog.py). Played in a browser by e2e/test_games.py."""

import re

import pytest

from app.widgets.games_catalog import _FOLDER, GAME_WIDGETS
from app.widgets.security import scan_widget_code


@pytest.mark.parametrize("suffix", ["html", "js"])
def test_every_file_is_a_game(suffix):
    files = {p.stem for p in _FOLDER.glob(f"*.{suffix}")} - {"_common"}
    assert files == {w["tags"][1] for w in GAME_WIDGETS}


@pytest.mark.parametrize("widget", GAME_WIDGETS, ids=lambda w: w["key"])
class TestEachGame:
    def test_passes_the_scan_with_nothing_flagged(self, widget):
        scan = scan_widget_code(widget["code"])
        assert (scan["score"], scan["issues"]) == (100, [])

    def test_uses_no_network(self, widget):
        assert re.findall(r"fetch\(https?:|https?://|WebSocket|import\(", widget["code"]) == []

    def test_says_how_to_play(self, widget):
        assert 'class="small"' in widget["code"]
