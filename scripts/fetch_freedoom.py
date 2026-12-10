"""Fetch Freedoom's game data and its engine's source, checking every checksum.

Run by the backend image build (Dockerfile, freedoom stage) into
app/widgets/freedoom/data/, which the asset route serves. Run it yourself to
play Freedoom from a checkout:

    uv run python scripts/fetch_freedoom.py app/widgets/freedoom/data

Anything whose SHA-256 differs from the pins in app/widgets/freedoom_catalog.py
is refused and the build fails.
"""

import hashlib
import io
import sys
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.widgets.freedoom_catalog import (  # noqa: E402
    ENGINE_SOURCE_FILE,
    ENGINE_SOURCE_SHA256,
    ENGINE_SOURCE_URL,
    GAME_LICENSE,
    GAME_RELEASE,
    GAME_WAD,
    GAME_ZIP_SHA256,
    GAME_ZIP_URL,
)

TIMEOUT_SECONDS = 120


def fetch(url: str, sha256: str) -> bytes:
    if not url.startswith("https://"):
        raise SystemExit(f"refusing a non-HTTPS URL: {url}")
    # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected - only the pinned freedoom_catalog URLs, https checked above, body checked against its SHA-256
    with urllib.request.urlopen(url, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310  # nosec B310 - https only, checked above
        body = response.read()
    got = hashlib.sha256(body).hexdigest()
    if got != sha256:
        raise SystemExit(f"checksum mismatch for {url}: got {got}, pinned {sha256}")
    return body


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    game = zipfile.ZipFile(io.BytesIO(fetch(GAME_ZIP_URL, GAME_ZIP_SHA256)))
    folder = f"freedoom-{GAME_RELEASE}"
    (out / GAME_WAD).write_bytes(game.read(f"{folder}/{GAME_WAD}"))
    (out / GAME_LICENSE).write_bytes(game.read(f"{folder}/COPYING.txt"))
    (out / ENGINE_SOURCE_FILE).write_bytes(fetch(ENGINE_SOURCE_URL, ENGINE_SOURCE_SHA256))
    print(f"Freedoom {GAME_RELEASE} and the engine's source are in {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
