"""Tests for app/learning/clubs.py, and the reading-club cap in app/groups."""

import pytest
from fastapi import HTTPException

from app.groups.access import member_limit
from app.groups.constants import CLUB_MAX_MEMBERS, MAX_MEMBERS
from app.groups.models import GroupChat


def _start(client, headers, post_id):
    return client.post("/learning/clubs", json={"post_id": post_id}, headers=headers)


def test_starting_a_club_makes_a_small_chat_about_the_post(client, db_session, reader, post):
    _, headers = reader
    club = _start(client, headers, post.id).json()
    assert (club["post_id"], club["member_count"], club["members"]) == (post.id, 1, ["reader"])
    assert club["title"].startswith("reading: They dug up")
    chat = db_session.get(GroupChat, club["chat_id"])
    assert (chat.club_post_id, member_limit(chat)) == (post.id, CLUB_MAX_MEMBERS)
    opened = client.get(f"/groups/{club['chat_id']}", headers=headers).json()
    assert opened["club_post_id"] == post.id


def test_lists_my_clubs_optionally_for_one_post(client, reader, create_post, author):
    _, headers = reader
    first, second = create_post(author, text="one"), create_post(author, text="two")
    _start(client, headers, first.id)
    _start(client, headers, second.id)
    assert len(client.get("/learning/clubs", headers=headers).json()["clubs"]) == 2
    only = client.get(f"/learning/clubs?post_id={first.id}", headers=headers).json()["clubs"]
    assert [club["post_id"] for club in only] == [first.id]


def test_ordinary_chats_keep_the_big_cap():
    assert member_limit(GroupChat(club_post_id=None)) == MAX_MEMBERS


def test_no_club_for_a_missing_post(client, reader):
    _, headers = reader
    assert _start(client, headers, 999).status_code == 404


def test_a_full_club_turns_people_away(db_session, reader, post, create_user, monkeypatch):
    from app.groups import invites
    from app.learning.clubs import start_club

    user, _ = reader
    club = start_club(user, post.id, db_session)
    chat = db_session.get(GroupChat, club.chat_id)
    monkeypatch.setattr(invites, "member_count", lambda *_: CLUB_MAX_MEMBERS)
    guest = create_user(username="guest")
    with pytest.raises(HTTPException) as refused:
        invites._seat(guest, chat, chat.rules_version, db_session)
    assert refused.value.status_code == 400
