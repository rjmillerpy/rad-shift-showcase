"""Music links: recognise a link to a music service and say how to show it.

People paste links to their profiles, artists, tracks, albums and playlists
on the music services they use. Each link is checked against that service's
real URL shapes and rebuilt from the parts that matched: nothing the person
typed beyond those parts is ever echoed back, and the player address comes
only from the table below. A link the table doesn't know is refused.

Players are each service's own embed (no keys, no accounts). Amazon Music,
Bandcamp (its player needs an id that isn't in the link), Pandora and
Last.fm have none we can use, so their links show as chips only.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import parse_qs, quote, unquote, urlsplit

PROFILE = "profile"
ARTIST = "artist"
TRACK = "track"
ALBUM = "album"
PLAYLIST = "playlist"
PODCAST = "podcast"
PLAYABLE = frozenset({TRACK, ALBUM, PLAYLIST, PODCAST})

_SLUG = r"[A-Za-z0-9_-]{1,100}"


@dataclass(frozen=True)
class MusicLink:
    service: str
    kind: str
    url: str  # rebuilt from the matched parts
    embed_url: str | None  # None: no player, a chip only
    embed_height: int


@dataclass(frozen=True)
class Service:
    key: str
    name: str
    hosts: frozenset[str]
    parse: Callable[[str, str, dict[str, list[str]]], MusicLink | None]  # host, path, query


def _one(query: dict[str, list[str]], name: str, pattern: str) -> str | None:
    values = query.get(name, [])
    return values[0] if len(values) == 1 and re.fullmatch(pattern, values[0]) else None


# ── Spotify ────────────────────────────────────────────────────────────────
_SPOTIFY_KINDS = {"track": TRACK, "album": ALBUM, "playlist": PLAYLIST, "artist": ARTIST,
                  "show": PODCAST, "episode": PODCAST}  # fmt: skip


def _spotify(host: str, path: str, query: dict) -> MusicLink | None:
    path = re.sub(r"^/intl-[a-z]{2}(?:-[A-Za-z]{2})?(?=/)", "", path)
    if m := re.fullmatch(r"/user/([A-Za-z0-9._-]{1,64})", path):
        return MusicLink("spotify", PROFILE, f"https://open.spotify.com/user/{m[1]}", None, 0)
    m = re.fullmatch(r"/(track|album|playlist|artist|show|episode)/([A-Za-z0-9]{22})", path)
    if not m:
        return None
    kind = _SPOTIFY_KINDS[m[1]]
    height = 152 if m[1] in {"track", "episode"} else 352
    return MusicLink("spotify", kind, f"https://open.spotify.com/{m[1]}/{m[2]}",
                     f"https://open.spotify.com/embed/{m[1]}/{m[2]}", height)  # fmt: skip


# ── Apple Music ────────────────────────────────────────────────────────────
_APPLE_KINDS = {"album": ALBUM, "playlist": PLAYLIST, "song": TRACK, "artist": ARTIST}


def _apple(host: str, path: str, query: dict) -> MusicLink | None:
    if m := re.fullmatch(r"/profile/([A-Za-z0-9._-]{1,64})", path):
        return MusicLink("apple_music", PROFILE, f"https://music.apple.com/profile/{m[1]}", None, 0)
    m = re.fullmatch(
        r"/([a-z]{2})/(album|playlist|song|artist)/(?:([^/]{1,200})/)?(\d{1,15}|pl\.[A-Za-z0-9.-]{1,64})",
        path,
    )
    if not m or (m[2] == "playlist") != m[4].startswith("pl."):
        return None
    country, kind, slug, item = m[1], m[2], quote(unquote(m[3] or "-"), safe="-._~"), m[4]
    tail = f"/{country}/{kind}/{slug}/{item}"
    track = _one(query, "i", r"\d{1,15}") if kind == "album" else None
    suffix = f"?i={track}" if track else ""
    if kind == "artist":
        return MusicLink("apple_music", ARTIST, f"https://music.apple.com{tail}", None, 0)
    height = 175 if kind == "song" or track else 450
    return MusicLink("apple_music", TRACK if track else _APPLE_KINDS[kind],
                     f"https://music.apple.com{tail}{suffix}",
                     f"https://embed.music.apple.com{tail}{suffix}", height)  # fmt: skip


# ── YouTube Music ──────────────────────────────────────────────────────────
def _youtube_music(host: str, path: str, query: dict) -> MusicLink | None:
    if path == "/watch" and (video := _one(query, "v", r"[A-Za-z0-9_-]{11}")):
        return MusicLink("youtube_music", TRACK, f"https://music.youtube.com/watch?v={video}",
                         f"https://www.youtube-nocookie.com/embed/{video}", 315)  # fmt: skip
    if path == "/playlist" and (playlist := _one(query, "list", r"[A-Za-z0-9_-]{2,64}")):
        return MusicLink("youtube_music", PLAYLIST,
                         f"https://music.youtube.com/playlist?list={playlist}",
                         f"https://www.youtube-nocookie.com/embed/videoseries?list={playlist}", 315)  # fmt: skip
    if m := re.fullmatch(r"/channel/(UC[A-Za-z0-9_-]{22})", path):
        return MusicLink(
            "youtube_music", ARTIST, f"https://music.youtube.com/channel/{m[1]}", None, 0
        )
    if m := re.fullmatch(r"/browse/(MPREb_[A-Za-z0-9_-]{1,40})", path):
        return MusicLink(
            "youtube_music", ALBUM, f"https://music.youtube.com/browse/{m[1]}", None, 0
        )
    if m := re.fullmatch(r"/@([A-Za-z0-9._-]{3,30})", path):
        return MusicLink("youtube_music", PROFILE, f"https://music.youtube.com/@{m[1]}", None, 0)
    return None


# ── SoundCloud ─────────────────────────────────────────────────────────────
# First parts of the path that are SoundCloud's own pages, not people.
_SOUNDCLOUD_PAGES = frozenset({"discover", "search", "stream", "you", "upload", "settings",
                               "charts", "messages", "notifications", "pages", "terms-of-use",
                               "people", "jobs", "imprint", "mobile", "pro", "connect", "tags",
                               "feed", "signin", "logout", "artists", "embed"})  # fmt: skip
_SOUNDCLOUD_SUBPAGES = frozenset({"likes", "followers", "following", "tracks", "albums", "sets",
                                  "reposts", "popular-tracks", "comments", "spotlight"})  # fmt: skip


def _soundcloud(host: str, path: str, query: dict) -> MusicLink | None:
    m = re.fullmatch(r"/([a-z0-9_-]{1,64})(?:/(sets/)?([a-z0-9_-]{1,120}))?", path)
    if not m or m[1] in _SOUNDCLOUD_PAGES or (m[3] and not m[2] and m[3] in _SOUNDCLOUD_SUBPAGES):
        return None
    if not m[3]:
        return MusicLink("soundcloud", PROFILE, f"https://soundcloud.com/{m[1]}", None, 0)
    url = f"https://soundcloud.com/{m[1]}/{m[2] or ''}{m[3]}"
    player = f"https://w.soundcloud.com/player/?url={quote(url, safe='')}&visual=true"
    return MusicLink("soundcloud", PLAYLIST if m[2] else TRACK, url, player, 300 if m[2] else 166)


# ── Deezer ─────────────────────────────────────────────────────────────────
_DEEZER_KINDS = {"track": TRACK, "album": ALBUM, "playlist": PLAYLIST, "artist": ARTIST,
                 "profile": PROFILE}  # fmt: skip


def _deezer(host: str, path: str, query: dict) -> MusicLink | None:
    m = re.fullmatch(r"(?:/[a-z]{2})?/(track|album|playlist|artist|profile)/(\d{1,15})", path)
    if not m:
        return None
    url = f"https://www.deezer.com/{m[1]}/{m[2]}"
    if m[1] == "profile":
        return MusicLink("deezer", PROFILE, url, None, 0)
    return MusicLink("deezer", _DEEZER_KINDS[m[1]], url,
                     f"https://widget.deezer.com/widget/auto/{m[1]}/{m[2]}",
                     150 if m[1] == "track" else 300)  # fmt: skip


# ── Tidal ──────────────────────────────────────────────────────────────────
_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"


def _tidal(host: str, path: str, query: dict) -> MusicLink | None:
    m = re.fullmatch(
        rf"(?:/browse)?/(?:(track|album|artist)/(\d{{1,15}})|(playlist)/({_UUID}))", path
    )
    if not m:
        return None
    kind, item = (m[1], m[2]) if m[1] else (m[3], m[4])
    url = f"https://tidal.com/browse/{kind}/{item}"
    if kind == "artist":
        return MusicLink("tidal", ARTIST, url, None, 0)
    return MusicLink("tidal", {"track": TRACK, "album": ALBUM, "playlist": PLAYLIST}[kind], url,
                     f"https://embed.tidal.com/{kind}s/{item}", 120 if kind == "track" else 400)  # fmt: skip


# ── Amazon Music (no player) ───────────────────────────────────────────────
_AMAZON_HOSTS = frozenset(f"music.amazon.{tld}" for tld in (
    "com", "co.uk", "de", "fr", "it", "es", "ca", "com.au", "co.jp", "in", "com.br", "com.mx"))  # fmt: skip
_AMAZON_KINDS = {"albums": ALBUM, "tracks": TRACK, "playlists": PLAYLIST,
                 "user-playlists": PLAYLIST, "artists": ARTIST, "podcasts": PODCAST}  # fmt: skip


def _amazon(host: str, path: str, query: dict) -> MusicLink | None:
    m = re.fullmatch(
        r"/(albums|tracks|playlists|user-playlists|artists|podcasts)/([A-Za-z0-9]{8,40})", path
    )
    if not m:
        return None
    return MusicLink("amazon_music", _AMAZON_KINDS[m[1]], f"https://{host}/{m[1]}/{m[2]}", None, 0)


# ── Bandcamp (no player: it needs an id the link doesn't carry) ────────────
def _bandcamp(host: str, path: str, query: dict) -> MusicLink | None:
    site = re.fullmatch(r"([a-z0-9-]{1,63})\.bandcamp\.com", host)
    m = re.fullmatch(r"(?:/(album|track)/([a-z0-9-]{1,120}))?/?", path)
    if not site or not m or site[1] in {"www", "daily", "blog", "get"}:
        return None
    base = f"https://{site[1]}.bandcamp.com"
    if not m[1]:
        return MusicLink("bandcamp", ARTIST, base, None, 0)
    return MusicLink(
        "bandcamp", ALBUM if m[1] == "album" else TRACK, f"{base}/{m[1]}/{m[2]}", None, 0
    )


# ── Audiomack ──────────────────────────────────────────────────────────────
_AUDIOMACK_PAGES = frozenset({"embed", "search", "trending-now", "top-songs", "top-albums",
                              "playlists", "about", "upload", "dashboard", "login", "join",
                              "world", "premium", "notifications", "feed", "creators"})  # fmt: skip


def _audiomack(host: str, path: str, query: dict) -> MusicLink | None:
    m = re.fullmatch(rf"/({_SLUG})(?:/(song|album|playlist)/({_SLUG}))?", path)
    if not m or m[1].lower() in _AUDIOMACK_PAGES:
        return None
    if not m[2]:
        return MusicLink("audiomack", ARTIST, f"https://audiomack.com/{m[1]}", None, 0)
    return MusicLink("audiomack", {"song": TRACK, "album": ALBUM, "playlist": PLAYLIST}[m[2]],
                     f"https://audiomack.com/{m[1]}/{m[2]}/{m[3]}",
                     f"https://audiomack.com/embed/{m[2]}/{m[1]}/{m[3]}",
                     252 if m[2] == "song" else 400)  # fmt: skip


# ── Pandora and Last.fm (no players) ───────────────────────────────────────
def _pandora(host: str, path: str, query: dict) -> MusicLink | None:
    if m := re.fullmatch(r"/profile/([A-Za-z0-9_.-]{1,64})", path):
        return MusicLink("pandora", PROFILE, f"https://www.pandora.com/profile/{m[1]}", None, 0)
    if m := re.fullmatch(
        rf"/artist/({_SLUG})(?:/({_SLUG}))?(?:/({_SLUG}))?/(AR|AL|TR)([A-Za-z0-9]{{6,40}})", path
    ):
        kind = {"AR": ARTIST, "AL": ALBUM, "TR": TRACK}[m[4]]
        parts = "/".join(p for p in (m[1], m[2], m[3]) if p)
        return MusicLink(
            "pandora", kind, f"https://www.pandora.com/artist/{parts}/{m[4]}{m[5]}", None, 0
        )
    return None


def _lastfm(host: str, path: str, query: dict) -> MusicLink | None:
    if m := re.fullmatch(r"/user/([A-Za-z][A-Za-z0-9_-]{1,14})", path):
        return MusicLink("lastfm", PROFILE, f"https://www.last.fm/user/{m[1]}", None, 0)
    if m := re.fullmatch(r"/music/([A-Za-z0-9+%._-]{1,120})", path):
        return MusicLink("lastfm", ARTIST, f"https://www.last.fm/music/{m[1]}", None, 0)
    return None


SERVICES: tuple[Service, ...] = (
    Service("spotify", "Spotify", frozenset({"open.spotify.com"}), _spotify),
    Service("apple_music", "Apple Music", frozenset({"music.apple.com"}), _apple),
    Service("youtube_music", "YouTube Music", frozenset({"music.youtube.com"}), _youtube_music),
    Service(
        "soundcloud",
        "SoundCloud",
        frozenset({"soundcloud.com", "www.soundcloud.com", "m.soundcloud.com"}),
        _soundcloud,
    ),  # fmt: skip
    Service("deezer", "Deezer", frozenset({"www.deezer.com", "deezer.com"}), _deezer),
    Service("tidal", "Tidal", frozenset({"tidal.com", "listen.tidal.com"}), _tidal),
    Service("amazon_music", "Amazon Music", _AMAZON_HOSTS, _amazon),
    Service("bandcamp", "Bandcamp", frozenset(), _bandcamp),  # any *.bandcamp.com
    Service(
        "audiomack", "Audiomack", frozenset({"audiomack.com", "www.audiomack.com"}), _audiomack
    ),
    Service("pandora", "Pandora", frozenset({"www.pandora.com", "pandora.com"}), _pandora),
    Service("lastfm", "Last.fm", frozenset({"www.last.fm", "last.fm"}), _lastfm),
)
SERVICE_NAMES = {s.key: s.name for s in SERVICES}

# Every address a player may load from; the page checks embeds against these too.
EMBED_ORIGINS = (
    "https://open.spotify.com/embed/",
    "https://embed.music.apple.com/",
    "https://www.youtube-nocookie.com/embed/",
    "https://w.soundcloud.com/player/",
    "https://widget.deezer.com/widget/",
    "https://embed.tidal.com/",
    "https://audiomack.com/embed/",
)


def _service_for(host: str) -> Service | None:
    if host.endswith(".bandcamp.com"):
        return next(s for s in SERVICES if s.key == "bandcamp")
    return next((s for s in SERVICES if host in s.hosts), None)


def parse_music_link(raw: str) -> MusicLink | None:
    """The link as one we know, or None. Only https, no user/password or port."""
    text = raw.strip()
    if len(text) > 500 or any(c.isspace() or ord(c) < 32 for c in text):
        return None
    if not re.match(r"(?i)https?://", text):
        text = f"https://{text}"
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme.lower() not in {"http", "https"} or parts.username or parts.password or port:
        return None
    host = (parts.hostname or "").lower()
    service = _service_for(host)
    if service is None:
        return None
    path = parts.path.rstrip("/") if parts.path not in {"", "/"} else ""
    link = service.parse(host, path, parse_qs(parts.query, keep_blank_values=True))
    if (
        link is not None
        and link.embed_url is not None
        and not link.embed_url.startswith(EMBED_ORIGINS)
    ):
        return None  # a table bug, never a player from anywhere else
    return link
