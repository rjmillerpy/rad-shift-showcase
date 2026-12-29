"""The moderators' report queue on real Postgres (unit tests run on SQLite, which hid a bug).

Postgres refuses a constant in GROUP BY; the queue's "how many other reports"
count grouped by one for every report that isn't about a chat message, so
the whole queue failed as soon as one such report was open.
"""

import uuid

import httpx
import psycopg2

from e2e.helpers import DB_DSN, latest_post_id


def _make_moderator(username: str) -> None:
    conn = psycopg2.connect(DB_DSN)
    with conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE users SET is_admin = true,"
            " two_step_on_at = extract(epoch from now())::int WHERE username = %s",
            (username,),
        )
        assert cur.rowcount == 1
    conn.close()


def test_the_queue_lists_a_post_report(api: httpx.Client, person) -> None:
    author, author_token, _ = person()
    _, reporter_token, _ = person()
    mod, mod_token, _ = person()
    _make_moderator(mod)
    text = f"report me {uuid.uuid4().hex[:8]}"
    api.post(
        "/posts/add", data={"text": text}, headers={"Authorization": f"Bearer {author_token}"}
    ).raise_for_status()
    post_id = latest_post_id(author)
    api.post(
        f"/posts/report/{post_id}",
        json={"reason": "spam"},
        headers={"Authorization": f"Bearer {reporter_token}"},
    ).raise_for_status()
    resp = api.get("/admin/reports", headers={"Authorization": f"Bearer {mod_token}"})
    assert resp.status_code == 200, resp.text
    assert any(r.get("target_id") == post_id for r in resp.json()["reports"])
