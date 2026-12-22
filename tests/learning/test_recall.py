"""Tests for app/learning/recall.py, through /learning."""

import time

import pytest

from app.learning.constants import FIRST_DUE_SECONDS, SHOWN_FOR_SECONDS
from app.learning.models import RecallAnswer, RecallCard
from app.posts.models import PostSave


def _card(client, headers, post_id, question=None):
    body = {"post_id": post_id} | ({"question": question} if question is not None else {})
    return client.post("/learning/cards", json=body, headers=headers)


def _make_due(db, card_id, ago=60):
    db.query(RecallCard).filter_by(id=card_id).update({"due_at": int(time.time()) - ago})
    db.commit()


def _today(client, headers):
    return client.get("/learning/today", headers=headers).json()["card"]


class TestMakingACard:
    def test_saves_the_post_and_comes_back_in_two_days(self, client, db_session, reader, post):
        user, headers = reader
        card = _card(client, headers, post.id, "why the parking lot?").json()
        assert card["question"] == "why the parking lot?"
        assert card["due_at"] - card["created_at"] == FIRST_DUE_SECONDS
        assert db_session.query(PostSave).filter_by(user_id=user.id, post_id=post.id).count() == 1

    def test_again_just_changes_the_question(self, client, db_session, reader, post):
        _, headers = reader
        first = _card(client, headers, post.id, "one").json()
        second = _card(client, headers, post.id, "   ").json()
        assert (second["id"], second["question"]) == (first["id"], None)
        assert db_session.query(PostSave).count() == 1

    @pytest.mark.parametrize("draft", [True])
    def test_not_for_a_draft(self, client, reader, create_post, author, draft):
        _, headers = reader
        assert _card(client, headers, create_post(author, is_draft=draft).id).status_code == 404

    def test_dropping_keeps_the_save(self, client, db_session, reader, post):
        _, headers = reader
        _card(client, headers, post.id)
        assert client.delete(f"/learning/cards/{post.id}", headers=headers).status_code == 204
        assert db_session.query(RecallCard).count() == 0
        assert db_session.query(PostSave).count() == 1


class TestToday:
    def test_nothing_before_its_due(self, client, reader, post):
        _, headers = reader
        _card(client, headers, post.id)
        assert _today(client, headers) is None

    def test_a_due_card_shows_with_its_excerpt(self, client, db_session, reader, post):
        _, headers = reader
        card = _card(client, headers, post.id, "why?").json()
        _make_due(db_session, card["id"])
        today = _today(client, headers)
        assert (today["id"], today["question"], today["author_username"]) == (
            card["id"],
            "why?",
            "author",
        )
        assert today["excerpt"].startswith("They dug up")

    def test_one_a_day(self, client, db_session, reader, create_post, author):
        _, headers = reader
        ids = [
            _card(client, headers, create_post(author, text=f"p{i}").id).json()["id"]
            for i in range(2)
        ]
        for card_id in ids:
            _make_due(db_session, card_id)
        first = _today(client, headers)
        assert _today(client, headers)["id"] == first["id"]  # same card on reload
        client.post(
            f"/learning/cards/{first['id']}/answer", json={"result": "got_it"}, headers=headers
        )
        assert _today(client, headers) is None  # answered: nothing more today

    def test_the_next_one_comes_the_next_day(self, client, db_session, reader, create_post, author):
        _, headers = reader
        ids = [
            _card(client, headers, create_post(author, text=f"p{i}").id).json()["id"]
            for i in range(2)
        ]
        for card_id in ids:
            _make_due(db_session, card_id)
        first = _today(client, headers)
        client.post(
            f"/learning/cards/{first['id']}/answer", json={"result": "not_yet"}, headers=headers
        )
        db_session.query(RecallCard).filter_by(id=first["id"]).update(
            {"shown_at": int(time.time()) - SHOWN_FOR_SECONDS - 1}
        )
        db_session.commit()
        assert _today(client, headers)["id"] != first["id"]

    def test_switched_off_means_nothing_comes_back(self, client, db_session, reader, post):
        _, headers = reader
        _make_due(db_session, _card(client, headers, post.id).json()["id"])
        client.put(
            "/learning/settings",
            json={"recall_on": False, "record_activity": True},
            headers=headers,
        )
        assert _today(client, headers) is None


class TestAnswering:
    @pytest.mark.parametrize(
        ("result", "kept"), [("got_it", 1), ("not_yet", 1), ("another_time", 0)]
    )
    def test_answers_are_kept_for_looking_back(
        self, client, db_session, reader, post, result, kept
    ):
        _, headers = reader
        card = _card(client, headers, post.id).json()
        response = client.post(
            f"/learning/cards/{card['id']}/answer", json={"result": result}, headers=headers
        )
        assert response.json()["next_due_at"] > time.time()
        assert db_session.query(RecallAnswer).count() == kept

    def test_not_kept_when_recording_is_off(self, client, db_session, reader, post):
        _, headers = reader
        client.put(
            "/learning/settings",
            json={"recall_on": True, "record_activity": False},
            headers=headers,
        )
        card = _card(client, headers, post.id).json()
        client.post(
            f"/learning/cards/{card['id']}/answer", json={"result": "got_it"}, headers=headers
        )
        assert db_session.query(RecallAnswer).count() == 0

    def test_only_your_own_cards(self, client, reader, post, create_user, auth_header):
        _, headers = reader
        card = _card(client, headers, post.id).json()
        create_user(username="nosy")
        response = client.post(
            f"/learning/cards/{card['id']}/answer",
            json={"result": "got_it"},
            headers=auth_header("nosy"),
        )
        assert response.status_code == 404

    def test_unknown_results_are_refused(self, client, reader, post):
        _, headers = reader
        card = _card(client, headers, post.id).json()
        response = client.post(
            f"/learning/cards/{card['id']}/answer", json={"result": "nailed_it"}, headers=headers
        )
        assert response.status_code == 422
