"""Music links and the profile song: set yours, check a link while typing.

Included in profile_router (views.py), so served under /profile; every path
has two segments, so none meets its /{username} catch-all. What is stored is
the rebuilt URL; it is parsed again on every read, so a tightened rule
applies to links saved before it.
"""

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth.models import User
from app.common.db import get_db
from app.common.deps import required_user

from .music import PLAYABLE, SERVICE_NAMES, MusicLink, parse_music_link
from .schema import MusicCheckRequest, MusicLinkOut, MusicResponse, MusicSettings

music_router = APIRouter()
NOT_RECOGNISED = "Not a link to a music service we know"
NOT_PLAYABLE = "Your profile song must be a track, album, playlist or podcast with a player"


def _out(link: MusicLink) -> dict:
    return {**asdict(link), "service_name": SERVICE_NAMES[link.service]}


def stored_music(user: User) -> dict:
    """The user's links and song as shown; anything no longer recognised is left out."""
    saved: Any = user.music_links
    stored: list[Any] = saved if isinstance(saved, list) else []
    links = [link for raw in stored if isinstance(raw, str) and (link := parse_music_link(raw))]
    song_url: Any = user.profile_song
    song = parse_music_link(song_url) if isinstance(song_url, str) and song_url else None
    return {
        "links": [_out(link) for link in links],
        "song": _out(song) if song and song.embed_url else None,
    }


@music_router.get("/me/music")
def get_my_music(user: User = Depends(required_user)) -> MusicResponse:
    return MusicResponse.model_validate(stored_music(user))


@music_router.post("/me/music/check")
def check_music_link(body: MusicCheckRequest, user: User = Depends(required_user)) -> MusicLinkOut:
    """How a pasted link would show, so the editor can preview it."""
    link = parse_music_link(body.url)
    if link is None:
        raise HTTPException(status_code=422, detail=NOT_RECOGNISED)
    return MusicLinkOut.model_validate(_out(link))


@music_router.put("/me/music")
def set_my_music(
    body: MusicSettings, user: User = Depends(required_user), db: Session = Depends(get_db)
) -> MusicResponse:
    parsed = [parse_music_link(raw) for raw in body.links]
    bad = [n + 1 for n, link in enumerate(parsed) if link is None]
    if bad:
        raise HTTPException(
            status_code=422, detail=f"{NOT_RECOGNISED} (link {', '.join(map(str, bad))})"
        )
    song = parse_music_link(body.song) if body.song else None
    if body.song and (song is None or song.kind not in PLAYABLE or not song.embed_url):
        raise HTTPException(status_code=422, detail=NOT_PLAYABLE)
    urls = list(dict.fromkeys(link.url for link in parsed if link))  # same link twice: once
    user.music_links = urls or None  # type: ignore[assignment]
    user.profile_song = song.url if song else None  # type: ignore[assignment]
    db.commit()
    return MusicResponse.model_validate(stored_music(user))
