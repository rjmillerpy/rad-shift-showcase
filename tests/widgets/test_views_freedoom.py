"""Freedoom's files (GET /widgets/assets/freedoom/{name})."""

import pytest

from app.widgets import freedoom_catalog as fc


def test_serves_the_engine_to_any_origin_as_wasm(client):
    resp = client.get("/widgets/assets/freedoom/engine.wasm")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/wasm"
    assert resp.headers["access-control-allow-origin"] == "*"
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.content == (fc.FOLDER / "engine.wasm").read_bytes()


def test_serves_the_source_offer_and_licenses(client):
    assert fc.ENGINE_COMMIT in client.get("/widgets/assets/freedoom/SOURCE.txt").text
    assert (
        "GNU GENERAL PUBLIC LICENSE"
        in client.get("/widgets/assets/freedoom/LICENSE-GPL-2.0.txt").text
    )
    assert "page_frame" in client.get("/widgets/assets/freedoom/platform.c").text


def test_serves_fetched_game_data_when_the_image_has_it(client, tmp_path, monkeypatch):
    (tmp_path / fc.GAME_WAD).write_bytes(b"IWAD")
    monkeypatch.setitem(fc.ASSETS, fc.GAME_WAD, (tmp_path, "application/octet-stream"))
    assert client.get(f"/widgets/assets/freedoom/{fc.GAME_WAD}").content == b"IWAD"


def test_says_so_when_the_game_data_isnt_installed(client, tmp_path, monkeypatch):
    monkeypatch.setitem(fc.ASSETS, fc.GAME_WAD, (tmp_path, "application/octet-stream"))
    assert client.get(f"/widgets/assets/freedoom/{fc.GAME_WAD}").status_code == 404


@pytest.mark.parametrize(
    "name", ["game.html", "..%2Ffreedoom_catalog.py", "%2e%2e", "engine.WASM", "nothing"]
)
def test_serves_nothing_else(client, name):
    assert client.get(f"/widgets/assets/freedoom/{name}").status_code == 404
