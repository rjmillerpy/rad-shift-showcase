"""Music links: real link shapes from each service, and links that must be refused."""

import pytest

from app.profile.music import EMBED_ORIGINS, SERVICES, parse_music_link

SPOTIFY_ID = "4cOdK2wGLETKBW3PvgPWqT"
TIDAL_PLAYLIST = "0b5df380-47d5-48b6-9d1a-1c8a5d0f0e0d"

# (pasted, service, kind, rebuilt url, player or None)
GOOD = [
    (f"https://open.spotify.com/track/{SPOTIFY_ID}?si=abc123", "spotify", "track",
     f"https://open.spotify.com/track/{SPOTIFY_ID}", f"https://open.spotify.com/embed/track/{SPOTIFY_ID}"),
    (f"https://open.spotify.com/intl-de/album/{SPOTIFY_ID}", "spotify", "album",
     f"https://open.spotify.com/album/{SPOTIFY_ID}", f"https://open.spotify.com/embed/album/{SPOTIFY_ID}"),
    (f"open.spotify.com/episode/{SPOTIFY_ID}", "spotify", "podcast",
     f"https://open.spotify.com/episode/{SPOTIFY_ID}", f"https://open.spotify.com/embed/episode/{SPOTIFY_ID}"),
    ("https://open.spotify.com/user/someone.else", "spotify", "profile",
     "https://open.spotify.com/user/someone.else", None),
    ("https://music.apple.com/us/album/thriller/269572838?i=269573364", "apple_music", "track",
     "https://music.apple.com/us/album/thriller/269572838?i=269573364",
     "https://embed.music.apple.com/us/album/thriller/269572838?i=269573364"),
    ("https://music.apple.com/gb/playlist/hits/pl.f4d106fed2bd41149aaacabb233eb5eb", "apple_music", "playlist",
     "https://music.apple.com/gb/playlist/hits/pl.f4d106fed2bd41149aaacabb233eb5eb",
     "https://embed.music.apple.com/gb/playlist/hits/pl.f4d106fed2bd41149aaacabb233eb5eb"),
    ("https://music.apple.com/jp/album/あ/123", "apple_music", "album",
     "https://music.apple.com/jp/album/%E3%81%82/123", "https://embed.music.apple.com/jp/album/%E3%81%82/123"),
    ("https://music.apple.com/us/artist/someone/909253", "apple_music", "artist",
     "https://music.apple.com/us/artist/someone/909253", None),
    ("https://music.youtube.com/watch?v=dQw4w9WgXcQ&feature=share", "youtube_music", "track",
     "https://music.youtube.com/watch?v=dQw4w9WgXcQ", "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ"),
    ("https://music.youtube.com/playlist?list=PLabc123_-", "youtube_music", "playlist",
     "https://music.youtube.com/playlist?list=PLabc123_-",
     "https://www.youtube-nocookie.com/embed/videoseries?list=PLabc123_-"),
    ("https://music.youtube.com/channel/UCabcdefghijklmnopqrstuv", "youtube_music", "artist",
     "https://music.youtube.com/channel/UCabcdefghijklmnopqrstuv", None),
    ("https://soundcloud.com/forss/flickermood", "soundcloud", "track", "https://soundcloud.com/forss/flickermood",
     "https://w.soundcloud.com/player/?url=https%3A%2F%2Fsoundcloud.com%2Fforss%2Fflickermood&visual=true"),
    ("https://m.soundcloud.com/forss/sets/soulhack", "soundcloud", "playlist",
     "https://soundcloud.com/forss/sets/soulhack",
     "https://w.soundcloud.com/player/?url=https%3A%2F%2Fsoundcloud.com%2Fforss%2Fsets%2Fsoulhack&visual=true"),
    ("https://soundcloud.com/forss/", "soundcloud", "profile", "https://soundcloud.com/forss", None),
    ("https://www.deezer.com/en/track/3135556", "deezer", "track", "https://www.deezer.com/track/3135556",
     "https://widget.deezer.com/widget/auto/track/3135556"),
    ("https://www.deezer.com/profile/12345", "deezer", "profile", "https://www.deezer.com/profile/12345", None),
    ("https://tidal.com/browse/track/77646168", "tidal", "track", "https://tidal.com/browse/track/77646168",
     "https://embed.tidal.com/tracks/77646168"),
    (f"https://listen.tidal.com/playlist/{TIDAL_PLAYLIST}", "tidal", "playlist",
     f"https://tidal.com/browse/playlist/{TIDAL_PLAYLIST}", f"https://embed.tidal.com/playlists/{TIDAL_PLAYLIST}"),
    ("https://music.amazon.co.uk/albums/B08X1234AB", "amazon_music", "album",
     "https://music.amazon.co.uk/albums/B08X1234AB", None),
    ("https://radiohead.bandcamp.com/album/in-rainbows", "bandcamp", "album",
     "https://radiohead.bandcamp.com/album/in-rainbows", None),
    ("https://radiohead.bandcamp.com/", "bandcamp", "artist", "https://radiohead.bandcamp.com", None),
    ("https://audiomack.com/eminem/song/lose-yourself", "audiomack", "track",
     "https://audiomack.com/eminem/song/lose-yourself", "https://audiomack.com/embed/song/eminem/lose-yourself"),
    ("https://www.pandora.com/profile/someone", "pandora", "profile", "https://www.pandora.com/profile/someone", None),
    ("https://www.pandora.com/artist/adele/ARb2dj7Kc7hl7jl", "pandora", "artist",
     "https://www.pandora.com/artist/adele/ARb2dj7Kc7hl7jl", None),
    ("https://www.last.fm/user/rj_listens", "lastfm", "profile", "https://www.last.fm/user/rj_listens", None),
]  # fmt: skip


@pytest.mark.parametrize(("pasted", "service", "kind", "url", "player"), GOOD)
def test_known_links(pasted, service, kind, url, player):
    link = parse_music_link(pasted)
    assert link is not None
    assert (link.service, link.kind, link.url, link.embed_url) == (service, kind, url, player)
    assert link.embed_height > 0 if player else link.embed_height == 0


BAD = [
    "",
    "javascript:alert(1)",
    "data:text/html,<script>alert(1)</script>",
    "ftp://open.spotify.com/track/" + SPOTIFY_ID,
    "https://open.spotify.com.evil.com/track/" + SPOTIFY_ID,  # look-alike host
    "https://evil.com/open.spotify.com/track/" + SPOTIFY_ID,
    "https://user:pw@open.spotify.com/track/" + SPOTIFY_ID,
    "https://open.spotify.com:8443/track/" + SPOTIFY_ID,
    "https://open.spotify.com/track/short",
    "https://open.spotify.com/track/" + SPOTIFY_ID + "/../../embed",
    "https://open.spotify.com/track/ " + SPOTIFY_ID,
    "https://open.spotify.com/track/" + SPOTIFY_ID + "\n<script>",
    'https://music.apple.com/us/album/x/1"onload="alert(1)',
    "https://music.apple.com/us/playlist/x/123",  # playlists have pl. ids
    "https://music.youtube.com/watch?v=dQw4w9WgXcQ&v=xxxxxxxxxxx",  # two answers: neither
    "https://music.youtube.com/watch?v=<script>",
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ",  # YouTube, not YouTube Music
    "https://soundcloud.com/discover",
    "https://soundcloud.com/forss/likes",
    "https://on.soundcloud.com/abc",  # short links hide where they go
    "https://www.deezer.com/track/abc",
    "https://link.deezer.com/s/abc",
    "https://tidal.com/browse/playlist/not-a-uuid",
    "https://music.amazon.evil/albums/B08X1234AB",
    "https://www.bandcamp.com/",
    "https://x.bandcamp.com/album/../../etc",
    "https://audiomack.com/embed/song/a/b",
    "https://www.last.fm/user/<b>",
    "https://open.spotify.com/" + "a" * 600,
]


@pytest.mark.parametrize("pasted", BAD)
def test_refused(pasted):
    assert parse_music_link(pasted) is None


def test_every_player_comes_from_the_allowlist():
    for pasted, *_ in GOOD:
        link = parse_music_link(pasted)
        assert link is not None
        assert link.embed_url is None or link.embed_url.startswith(EMBED_ORIGINS)


def test_every_service_has_a_known_link():
    assert {s.key for s in SERVICES} == {row[1] for row in GOOD}
