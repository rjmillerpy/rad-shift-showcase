"""scripts/fetch_freedoom.py: nothing is kept unless its checksum matches the pin."""

import hashlib
import importlib.util
import io
import zipfile
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "fetch_freedoom", Path(__file__).parents[2] / "scripts" / "fetch_freedoom.py"
)
fetch_freedoom = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fetch_freedoom)


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(f"freedoom-{fetch_freedoom.GAME_RELEASE}/freedoom1.wad", b"IWAD")
        z.writestr(f"freedoom-{fetch_freedoom.GAME_RELEASE}/COPYING.txt", b"BSD")
    return buf.getvalue()


def test_refuses_plain_http():
    with pytest.raises(SystemExit, match="non-HTTPS"):
        fetch_freedoom.fetch("http://example.test/x", "0" * 64)


def test_refuses_a_download_whose_checksum_differs(monkeypatch):
    monkeypatch.setattr(
        fetch_freedoom.urllib.request, "urlopen", lambda url, timeout: _Response(b"tampered")
    )
    with pytest.raises(SystemExit, match="checksum mismatch"):
        fetch_freedoom.fetch("https://example.test/x", "0" * 64)


def test_keeps_the_game_file_license_and_engine_source(monkeypatch, tmp_path):
    game, source = _zip(), b"source tarball"
    bodies = {fetch_freedoom.GAME_ZIP_URL: game, fetch_freedoom.ENGINE_SOURCE_URL: source}
    monkeypatch.setattr(
        fetch_freedoom.urllib.request, "urlopen", lambda url, timeout: _Response(bodies[url])
    )
    monkeypatch.setattr(fetch_freedoom, "GAME_ZIP_SHA256", hashlib.sha256(game).hexdigest())
    monkeypatch.setattr(fetch_freedoom, "ENGINE_SOURCE_SHA256", hashlib.sha256(source).hexdigest())
    fetch_freedoom.main(tmp_path / "data")
    out = tmp_path / "data"
    assert (out / "freedoom1.wad").read_bytes() == b"IWAD"
    assert (out / "COPYING-freedoom.txt").read_bytes() == b"BSD"
    assert (out / fetch_freedoom.ENGINE_SOURCE_FILE).read_bytes() == source


def test_writes_to_the_checkout_data_folder(monkeypatch):
    monkeypatch.chdir(fetch_freedoom.DATA_FOLDER.parents[3])  # the repository root
    assert (
        fetch_freedoom.destination("app/widgets/freedoom/data")
        == fetch_freedoom.DATA_FOLDER.resolve()
    )


def test_writes_to_the_image_build_folder():
    assert fetch_freedoom.destination("/freedoom-data") is fetch_freedoom.IMAGE_DATA


@pytest.mark.parametrize("argument", ["/etc", "../../tmp", "/freedoom-data/../etc", "app/widgets"])
def test_refuses_any_other_folder(argument):
    with pytest.raises(SystemExit, match="refusing to write"):
        fetch_freedoom.destination(argument)
