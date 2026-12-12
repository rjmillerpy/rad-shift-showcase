"""Stories: post one, see it for a day, see who saw it, report it, and it goes."""

import time

import pytest

from app.admin.models import Report
from app.stories.constants import STORIES_PER_DAY, STORY_KEEP_SECONDS, STORY_LIFETIME_SECONDS
from app.stories.models import Story, StoryView
from app.stories.service import purge_old_stories
from app.widgets.models import Widget
from tests.helpers import real_image


@pytest.fixture()
def ann(create_user, auth_header):
    create_user(username="ann")
    return auth_header("ann")


@pytest.fixture()
def ben(create_user, auth_header):
    create_user(username="ben")
    return auth_header("ben")


@pytest.fixture()
def widget(db_session, create_user):
    author = create_user(username="maker")

    def _make(status="approved"):
        w = Widget(author_id=author.id, title="Tidepool", category="game", language="html",
                   code="<p>hi</p>", status=status, icon_emoji="🐚", default_width=480,
                   default_height=360, created_at=1)  # fmt: skip
        db_session.add(w)
        db_session.commit()
        return w

    return _make


def _post(client, headers, files=None, **data):
    return client.post(
        "/stories", data={k: str(v) for k, v in data.items()}, files=files, headers=headers
    )


def _stories(client, username, headers=None):
    return client.get(f"/stories/user/{username}", headers=headers or {}).json()["stories"]


class TestPosting:
    def test_text_story(self, client, ann):
        resp = _post(client, ann, text="  good morning  ", background="ocean")
        assert resp.status_code == 200
        story = resp.json()
        assert (story["text"], story["background_color"], story["is_mine"]) == (
            "good morning",
            "#0b4f7c",
            True,
        )
        assert story["expires_at"] - story["created_at"] == STORY_LIFETIME_SECONDS

    def test_picture_story(self, client, ann):
        files = {"image": ("pic.jpg", real_image(), "image/jpeg")}
        story = _post(client, ann, files=files).json()
        assert "stories/ann_" in story["image_url"]

    def test_picture_must_be_an_image(self, client, ann):
        files = {"image": ("pic.html", b"<script>", "text/html")}
        assert _post(client, ann, files=files).status_code == 400

    def test_widget_story(self, client, ann, widget, db_session):
        w = widget()
        story = _post(client, ann, widget_id=w.id).json()
        assert story["widget"] == {
            "id": w.id,
            "title": "Tidepool",
            "icon_emoji": "🐚",
            "width": 480,
            "height": 360,
        }
        db_session.refresh(w)
        assert w.shares == 1

    @pytest.mark.parametrize("status", ["submitted", "rejected"])
    def test_only_store_widgets(self, client, ann, widget, status):
        assert _post(client, ann, widget_id=widget(status).id).status_code == 400
        assert _post(client, ann, widget_id=999_999).status_code == 400

    def test_a_widget_taken_out_of_the_store_stops_showing(self, client, ann, widget, db_session):
        w = widget()
        _post(client, ann, text="play this", widget_id=w.id)
        w.status = "rejected"
        db_session.commit()
        (story,) = _stories(client, "ann")
        assert story["widget"] is None and story["text"] == "play this"

    @pytest.mark.parametrize("data", [{}, {"text": "   "}])
    def test_must_have_something(self, client, ann, data):
        assert _post(client, ann, **data).status_code == 400

    @pytest.mark.parametrize("data", [{"text": "x" * 281}, {"text": "hi", "background": "#ff0000"}])
    def test_checked(self, client, ann, data):
        assert _post(client, ann, **data).status_code == 422

    def test_daily_limit(self, client, ann):
        for _ in range(STORIES_PER_DAY):
            assert _post(client, ann, text="again").status_code == 200
        assert _post(client, ann, text="one more").status_code == 429

    def test_needs_a_login(self, client):
        assert _post(client, {}, text="hi").status_code == 401


class TestWatching:
    def test_oldest_first_and_seen_once_watched(self, client, ann, ben):
        first = _post(client, ann, text="one").json()
        _post(client, ann, text="two")
        assert [s["text"] for s in _stories(client, "ann", ben)] == ["one", "two"]
        assert client.get("/profile/ann", headers=ben).json()["story_count"] == 2
        assert client.post(f"/stories/{first['id']}/view", headers=ben).json() == {"status": "seen"}
        client.post(f"/stories/{first['id']}/view", headers=ben)  # twice: still one view
        assert [s["seen"] for s in _stories(client, "ann", ben)] == [True, False]
        assert client.get("/profile/ann", headers=ben).json()["stories_seen"] is False

    def test_same_second_keeps_posting_order(self, client, ann, db_session):
        ids = [_post(client, ann, text=t).json()["id"] for t in ("first", "second", "third")]
        db_session.query(Story).update({"created_at": int(time.time()) - 30})
        db_session.commit()
        assert [s["id"] for s in _stories(client, "ann")] == ids

    def test_anyone_can_watch_without_logging_in(self, client, ann):
        _post(client, ann, text="hello world")
        assert [s["text"] for s in _stories(client, "ann")] == ["hello world"]

    def test_gone_after_a_day(self, client, ann, db_session):
        story_id = _post(client, ann, text="brief").json()["id"]
        story = db_session.get(Story, story_id)
        story.expires_at = int(time.time()) - 1
        db_session.commit()
        assert _stories(client, "ann") == []
        assert client.get("/profile/ann").json()["story_count"] == 0

    def test_banned_owner(self, client, ann, db_session):
        from app.auth.models import User

        _post(client, ann, text="hi")
        db_session.query(User).filter(User.username == "ann").update({"is_banned": True})
        db_session.commit()
        assert _stories(client, "ann") == []

    def test_unknown_user(self, client):
        assert client.get("/stories/user/nobody").status_code == 404


class TestOwner:
    def test_who_saw_it(self, client, ann, ben, create_user, auth_header):
        story_id = _post(client, ann, text="hi").json()["id"]
        client.post(f"/stories/{story_id}/view", headers=ben)
        client.post(f"/stories/{story_id}/view", headers=ann)  # your own views don't count
        viewers = client.get(f"/stories/{story_id}/viewers", headers=ann).json()
        assert (viewers["count"], [v["username"] for v in viewers["viewers"]]) == (1, ["ben"])

    def test_only_the_owner_sees_viewers_or_deletes(self, client, ann, ben):
        story_id = _post(client, ann, text="hi").json()["id"]
        assert client.get(f"/stories/{story_id}/viewers", headers=ben).status_code == 404
        assert client.delete(f"/stories/{story_id}", headers=ben).status_code == 404
        assert client.delete(f"/stories/{story_id}", headers=ann).json() == {"status": "deleted"}
        assert _stories(client, "ann") == []


class TestReports:
    def test_report_reaches_the_queue_with_its_owner(self, client, ann, ben, db_session):
        story_id = _post(client, ann, text="buy my coin").json()["id"]
        assert client.post(
            f"/stories/{story_id}/report", json={"reason": "scam"}, headers=ben
        ).json() == {"status": "created"}
        report = db_session.query(Report).one()
        assert (report.target_type, report.story_id) == ("story", story_id)
        assert report.reported_user_id == db_session.get(Story, story_id).user_id

    def test_not_your_own(self, client, ann):
        story_id = _post(client, ann, text="hi").json()["id"]
        assert (
            client.post(
                f"/stories/{story_id}/report", json={"reason": "x"}, headers=ann
            ).status_code
            == 400
        )


class TestPurge:
    def _old(self, db_session, ann_id, age):
        now = int(time.time())
        story = Story(user_id=ann_id, text="old", background="ink", created_at=now - age,
                      expires_at=now - age + STORY_LIFETIME_SECONDS)  # fmt: skip
        db_session.add(story)
        db_session.commit()
        return story.id

    def test_deletes_only_week_old_unreported_stories(self, client, ann, ben, db_session):
        from app.auth.models import User

        ann_id = db_session.query(User.id).filter(User.username == "ann").scalar()
        ben_id = db_session.query(User.id).filter(User.username == "ben").scalar()
        old = self._old(db_session, ann_id, STORY_LIFETIME_SECONDS + STORY_KEEP_SECONDS + 60)
        reported = self._old(db_session, ann_id, STORY_LIFETIME_SECONDS + STORY_KEEP_SECONDS + 60)
        recent = self._old(db_session, ann_id, STORY_LIFETIME_SECONDS + 60)  # expired, kept a while
        db_session.add(StoryView(story_id=old, viewer_id=ben_id, unix_timestamp=1))
        db_session.add(Report(reporter_user_id=ben_id, target_type="story", story_id=reported,
                              reported_user_id=ann_id, reason="x", status="pending", unix_timestamp=1))  # fmt: skip
        db_session.commit()
        assert purge_old_stories(db_session, int(time.time())) == 1
        assert {s.id for s in db_session.query(Story)} == {reported, recent}
        assert db_session.query(StoryView).count() == 0
