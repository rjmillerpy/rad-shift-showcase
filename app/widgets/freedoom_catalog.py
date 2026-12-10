"""Freedoom in the widget store (product roadmap Phase 4, game 17).

Freedoom's game data (BSD-3-Clause) played on doomgeneric (GPL-2.0), compiled
to WebAssembly with our own display and input layer (freedoom/engine/). It is
the one widget the scanner can't read (WebAssembly), so it always waits for an
admin's review, and every change to it waits again (catalog.py MANUAL_REVIEW).

What ships, and from where, is pinned here: the engine's source, the compiler
image, the built engine's checksum and the game data release. The backend
image fetches the game data and the engine's source at build time and checks
them (scripts/fetch_freedoom.py); scripts/build_freedoom_engine.sh rebuilds the
engine from the pinned source and compares it with the committed one.
"""

from pathlib import Path

FOLDER = Path(__file__).parent / "freedoom"
# What the backend image fetched (scripts/fetch_freedoom.py); empty in a checkout.
DATA_FOLDER = FOLDER / "data"

ENGINE_COMMIT = "e257a09527062bfb986b6e5e0780839b6cbd5b71"
ENGINE_SOURCE_URL = f"https://github.com/ozkl/doomgeneric/archive/{ENGINE_COMMIT}.tar.gz"
ENGINE_SOURCE_SHA256 = "26f8f60daa6c6e4d3c01e5eac9fb700d592dede803d13ac848154ff356b2a2e7"
ENGINE_SOURCE_FILE = f"doomgeneric-{ENGINE_COMMIT}.tar.gz"
EMSDK_IMAGE = "emscripten/emsdk:6.0.13@sha256:fb7864e398acfda863dfcea78b8bc8adad359fa60c6a0bbeb845931de64aa68a"
ENGINE_WASM_SHA256 = "152e3dcb5f63abac012b34800a8db34951379d1e25e954fda18a51967299781d"

GAME_RELEASE = "0.13.0"
GAME_ZIP_URL = f"https://github.com/freedoom/freedoom/releases/download/v{GAME_RELEASE}/freedoom-{GAME_RELEASE}.zip"
GAME_ZIP_SHA256 = "3f9b264f3e3ce503b4fb7f6bdcb1f419d93c7b546f4df3e874dd878db9688f59"
GAME_WAD = "freedoom1.wad"
GAME_LICENSE = "COPYING-freedoom.txt"

# Files the asset route serves (name: (folder, media type)). Nothing else.
ASSETS: dict[str, tuple[Path, str]] = {
    "engine.wasm": (FOLDER, "application/wasm"),
    GAME_WAD: (DATA_FOLDER, "application/octet-stream"),
    GAME_LICENSE: (DATA_FOLDER, "text/plain; charset=utf-8"),
    ENGINE_SOURCE_FILE: (DATA_FOLDER, "application/gzip"),
    "platform.c": (FOLDER / "engine", "text/plain; charset=utf-8"),
    "build.sh": (FOLDER / "engine", "text/plain; charset=utf-8"),
    "LICENSE-GPL-2.0.txt": (FOLDER / "engine", "text/plain; charset=utf-8"),
    "SOURCE.txt": (FOLDER, "text/plain; charset=utf-8"),
}
ASSET_PATH = "/widgets/assets/freedoom"

_HEIGHT = 520

FREEDOOM_WIDGETS: list[dict] = [
    {
        "key": "game-freedoom",
        "title": "Freedoom",
        "description": (
            "The free, open-source first-person shooter. Arrows move and turn, "
            "Ctrl fires, Space opens doors and presses switches, Shift runs, "
            "Alt + arrows strafes, 1-7 pick a weapon, Tab shows the map, Esc opens "
            "the menu. Find each level's EXIT switch; coloured doors need the "
            "matching keycard. Full controls under the game. Freedoom (BSD) on "
            f"doomgeneric (GPL-2.0): source and licenses at {ASSET_PATH}/SOURCE.txt"
        ),
        "category": "game",
        "icon_emoji": "\U0001f47e",
        "tags": ["game", "freedoom", "shooter"],
        "default_height": _HEIGHT,
        "code": (FOLDER / "game.html").read_text().replace("__ASSETS__", ASSET_PATH),
        "manual_review": True,
    }
]


def shell_pins() -> str:
    """The pins as shell assignments, for scripts/build_freedoom_engine.sh."""
    pins = {
        "ENGINE_COMMIT": ENGINE_COMMIT,
        "ENGINE_SOURCE_URL": ENGINE_SOURCE_URL,
        "ENGINE_SOURCE_SHA256": ENGINE_SOURCE_SHA256,
        "EMSDK_IMAGE": EMSDK_IMAGE,
        "ENGINE_WASM_SHA256": ENGINE_WASM_SHA256,
    }
    return "\n".join(f"{name}='{value}'" for name, value in pins.items())
