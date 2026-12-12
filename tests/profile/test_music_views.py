"""Setting music links and the profile song; how they show on the profile."""

import pytest

SONG = "https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT"
SC = "https://soundcloud.com/forss"


@pytest.fixture()
def ann(create_user, auth_header):
    create_user(username="ann")
    return auth_header("ann")


def test_set_and_show(client, ann):
    resp = client.put("/profile/me/music", json={"links": [SC, "music.apple.com/us/artist/x/1", SC], "song": SONG},
                      headers=ann)  # fmt: skip
    assert resp.status_code == 200
    body = resp.json()
    assert [link["service_name"] for link in body["links"]] == [
        "SoundCloud",
        "Apple Music",
    ]  # duplicate dropped
    assert (
        body["song"]["embed_url"] == "https://open.spotify.com/embed/track/4cOdK2wGLETKBW3PvgPWqT"
    )
    profile = client.get("/profile/ann").json()
    assert profile["profile_song"]["service"] == "spotify"
    assert [link["url"] for link in profile["music_links"]] == [
        SC,
        "https://music.apple.com/us/artist/x/1",
    ]
    assert client.get("/profile/me/music", headers=ann).json() == body


def test_clear(client, ann):
    client.put("/profile/me/music", json={"links": [SC], "song": SONG}, headers=ann)
    assert client.put("/profile/me/music", json={"links": []}, headers=ann).json() == {
        "links": [],
        "song": None,
    }


def test_unknown_link_is_named(client, ann):
    resp = client.put(
        "/profile/me/music", json={"links": [SC, "https://evil.example/x"]}, headers=ann
    )
    assert resp.status_code == 422
    assert "link 2" in resp.json()["detail"]


@pytest.mark.parametrize(
    "song", [SC, "https://music.amazon.com/albums/B08X1234AB", "https://evil.example"]
)
def test_song_needs_a_player(client, ann, song):
    assert (
        client.put("/profile/me/music", json={"links": [], "song": song}, headers=ann).status_code
        == 422
    )


def test_too_many_links(client, ann):
    links = [f"https://soundcloud.com/user{i}" for i in range(13)]
    assert client.put("/profile/me/music", json={"links": links}, headers=ann).status_code == 422


def test_check(client, ann):
    ok = client.post("/profile/me/music/check", json={"url": SONG}, headers=ann).json()
    assert (ok["service_name"], ok["kind"]) == ("Spotify", "track")
    assert (
        client.post("/profile/me/music/check", json={"url": "nope"}, headers=ann).status_code == 422
    )


def test_a_saved_link_no_longer_recognised_is_left_out(client, ann, db_session):
    from app.auth.models import User

    user = db_session.query(User).filter(User.username == "ann").one()
    user.music_links = [SC, "https://evil.example/x", 7]
    user.profile_song = "https://evil.example/song"
    db_session.commit()
    profile = client.get("/profile/ann").json()
    assert [link["url"] for link in profile["music_links"]] == [SC]
    assert profile["profile_song"] is None


@pytest.mark.parametrize(
    ("method", "path"), [("get", "/profile/me/music"), ("put", "/profile/me/music")]
)
def test_needs_a_login(client, method, path):
    assert (
        getattr(client, method)(
            path, **({"json": {"links": []}} if method == "put" else {})
        ).status_code
        == 401
    )
