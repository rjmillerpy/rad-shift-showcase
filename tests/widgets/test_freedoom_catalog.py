"""Freedoom's pins (app/widgets/freedoom_catalog.py): what ships is what's pinned."""

import hashlib
import re

from app.widgets import freedoom_catalog as fc


def test_the_committed_engine_is_the_one_pinned():
    """A swapped engine.wasm fails here; scripts/build_freedoom_engine.sh rebuilds it from source."""
    assert (
        hashlib.sha256((fc.FOLDER / "engine.wasm").read_bytes()).hexdigest()
        == fc.ENGINE_WASM_SHA256
    )


def test_the_source_offer_names_the_pins():
    offer = (fc.FOLDER / "SOURCE.txt").read_text()
    for pin in (fc.ENGINE_COMMIT, fc.ENGINE_WASM_SHA256, fc.GAME_RELEASE, fc.ENGINE_SOURCE_FILE):
        assert pin in offer


def test_every_served_file_in_the_repo_exists_and_the_rest_come_from_the_image():
    missing = [name for name, (folder, _) in fc.ASSETS.items() if not (folder / name).is_file()]
    fetched = {fc.GAME_WAD, fc.GAME_LICENSE, fc.ENGINE_SOURCE_FILE}
    assert set(missing) <= fetched
    assert all(fc.ASSETS[name][0] == fc.DATA_FOLDER for name in fetched)


def test_downloads_are_https_with_full_checksums():
    for url in (fc.ENGINE_SOURCE_URL, fc.GAME_ZIP_URL):
        assert url.startswith("https://")
    for digest in (fc.ENGINE_SOURCE_SHA256, fc.GAME_ZIP_SHA256, fc.ENGINE_WASM_SHA256):
        assert re.fullmatch(r"[0-9a-f]{64}", digest)
    assert re.fullmatch(r"emscripten/emsdk:[\d.]+@sha256:[0-9a-f]{64}", fc.EMSDK_IMAGE)


def test_the_store_entry_waits_for_review_and_points_at_the_files():
    (entry,) = fc.FREEDOOM_WIDGETS
    assert entry["manual_review"] is True
    assert "__ASSETS__" not in entry["code"]
    assert f'"{fc.ASSET_PATH}"' in entry["code"]
    assert f"{fc.ASSET_PATH}/SOURCE.txt" in entry["description"]


def test_shell_pins_are_shell_assignments():
    lines = fc.shell_pins().splitlines()
    assert lines[0] == f"ENGINE_COMMIT='{fc.ENGINE_COMMIT}'"
    assert all(re.fullmatch(r"[A-Z][A-Z0-9_]*='[^']+'", line) for line in lines)


# The help panel's key names, as the browser reports them (KeyboardEvent.key).
_HELP_KEYS = {
    "Ctrl": "Control",
    "Space": '" "',
    "Shift": "Shift",
    "Alt": "Alt",
    "Tab": "Tab",
    "Esc": "Escape",
    "Enter": "Enter",
    "←": "ArrowLeft",
    "→": "ArrowRight",
    "↑": "ArrowUp",
    "↓": "ArrowDown",
}


def test_the_controls_panel_names_only_keys_the_game_receives():
    """A key the help names but the page never passes to the engine would do nothing."""
    page = (fc.FOLDER / "game.html").read_text()
    help_panel = page[page.index('<details id="help">') : page.index("</details>")]
    keys_map = page[page.index("const KEYS = {") : page.index("};", page.index("const KEYS = {"))]
    named = set(re.findall(r"<kbd>([^<]+)</kbd>", help_panel))
    for name in named - {"1", "7", "Y"}:  # digits and letters pass straight through
        assert f"{_HELP_KEYS[name]}:" in keys_map, name
    assert {"Ctrl", "Space", "Tab", "Esc"} <= named


def test_the_store_description_covers_the_basics():
    (entry,) = fc.FREEDOOM_WIDGETS
    for words in ("Ctrl fires", "Space opens doors", "Tab shows the map", "EXIT", "keycard"):
        assert words in entry["description"]
