"""The live socket: sign in by message, events only after a commit, bad clients closed."""

import json

import pytest
from starlette.websockets import WebSocketDisconnect

from app.auth.models import User
from app.realtime.bus import publish


@pytest.fixture()
def ann(create_user, auth_header):
    create_user(username="ann")
    return auth_header("ann")["Authorization"].split()[1]


def _connect(client, token):
    ws = client.websocket_connect("/realtime/ws")
    socket = ws.__enter__()
    socket.send_text(json.dumps({"type": "auth", "token": token}))
    return ws, socket


def test_signs_in_with_a_message_and_answers_pings(client, ann):
    ws, socket = _connect(client, ann)
    try:
        assert json.loads(socket.receive_text()) == {"type": "ready"}
        socket.send_text('{"type":"ping"}')
        assert socket.receive_text() == '{"type":"pong"}'
    finally:
        ws.__exit__(None, None, None)


def test_bad_token_is_closed(client, ann):
    with client.websocket_connect("/realtime/ws") as socket:
        socket.send_text(json.dumps({"type": "auth", "token": "nope"}))
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_text()
        assert closed.value.code == 1008


def test_foreign_origin_is_refused(client, ann):
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect(
            "/realtime/ws", headers={"origin": "https://evil.example"}
        ) as socket,
    ):
        socket.receive_text()


def test_events_arrive_after_commit_and_not_after_rollback(client, ann, db_session):
    user_id = db_session.query(User.id).filter_by(username="ann").scalar()
    ws, socket = _connect(client, ann)
    try:
        socket.receive_text()  # ready
        publish(db_session, [user_id], {"type": "dm", "conversation_id": 1})
        db_session.rollback()
        publish(db_session, [user_id], {"type": "dm", "conversation_id": 2})
        db_session.commit()
        assert json.loads(socket.receive_text()) == {"type": "dm", "conversation_id": 2}
    finally:
        ws.__exit__(None, None, None)


def test_a_like_pushes_a_notification(
    client, ann, create_user, auth_header, create_post, db_session
):
    owner = db_session.query(User).filter_by(username="ann").one()
    post = create_post(owner)
    create_user(username="ben")
    ws, socket = _connect(client, ann)
    try:
        socket.receive_text()
        client.post(f"/posts/like/{post.id}", headers=auth_header("ben"))
        assert json.loads(socket.receive_text()) == {"type": "notification", "kind": "like"}
    finally:
        ws.__exit__(None, None, None)


def test_rollback_before_any_sql_still_drops_the_event(client, ann, db_session):
    """after_rollback alone misses this: no SQL ran, so no database transaction began."""
    from app.common.db import SessionLocal

    user_id = db_session.query(User.id).filter_by(username="ann").scalar()
    ws, socket = _connect(client, ann)
    try:
        socket.receive_text()  # ready
        fresh = SessionLocal()
        publish(fresh, [user_id], {"type": "dm", "conversation_id": 1})
        fresh.rollback()
        publish(fresh, [user_id], {"type": "dm", "conversation_id": 2})
        fresh.commit()
        fresh.close()
        assert json.loads(socket.receive_text()) == {"type": "dm", "conversation_id": 2}
    finally:
        ws.__exit__(None, None, None)


def test_the_listen_statement_names_the_channel_events_are_sent_on():
    from app.realtime.bus import CHANNEL, LISTEN_STATEMENT

    assert f"LISTEN {CHANNEL}" == LISTEN_STATEMENT


def test_the_account_lookup_never_runs_on_the_event_loop(client, ann, monkeypatch):
    """It once did: with the database pool used up, the whole server froze for 30 seconds."""
    import asyncio

    from app.realtime import views

    on_the_loop = []
    look_up = views._user_for

    def spy(token):
        try:
            asyncio.get_running_loop()
            on_the_loop.append(True)
        except RuntimeError:
            on_the_loop.append(False)
        return look_up(token)

    monkeypatch.setattr(views, "_user_for", spy)
    ws, socket = _connect(client, ann)
    try:
        assert json.loads(socket.receive_text()) == {"type": "ready"}
    finally:
        ws.__exit__(None, None, None)
    assert on_the_loop == [False]
