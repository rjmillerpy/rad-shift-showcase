"""Deleted posts and blog posts are erased for good once their waiting time is over."""

import time

import pytest

from app.admin.models import Report
from app.blog.models import BlogPost, BlogView
from app.common.hidden_rows import INCLUDE_REMOVED
from app.posts import purge
from app.posts.models import PostEdit, PostLike, PostModel, PostSave, Repost, Slop

LONG_AGO = 1


@pytest.fixture()
def erased_files(monkeypatch):
    urls = []
    monkeypatch.setattr(purge, "delete_public_object", urls.append)
    return urls


def _all(db, model):
    db.expire_all()
    return db.query(model).execution_options(**{INCLUDE_REMOVED: True}).all()


def _report(user, db, **target):
    report = Report(reporter_user_id=user.id, reason="spam", unix_timestamp=1, **target)
    db.add(report)
    db.commit()
    return report


def test_erases_the_post_its_files_and_what_hangs_off_it(
    db_session, create_user, create_post, erased_files
):
    user = create_user(username="purge_me")
    post, reply, kept = (create_post(user=user, text=t) for t in ("old", "reply", "kept"))
    post.deleted_at = LONG_AGO
    post.image_url = "https://b/1.png"
    post.image_urls = ["https://b/1.png", "https://b/shared.png"]
    post.image_variants = {"https://b/1.png": {"480": "https://b/1-480.webp"}}
    kept.image_urls = ["https://b/shared.png"]
    reply.parent_post_id = post.id
    db_session.add_all(
        [
            PostLike(user_id=user.id, post_id=post.id),
            PostSave(user_id=user.id, post_id=post.id),
            Repost(user_id=user.id, original_post_id=post.id),
            Slop(user_id=user.id, post_id=post.id, reason="x", unix_timestamp=1),
            PostEdit(post_id=post.id, text="older", replaced_at=1),
        ]
    )
    report = _report(user, db_session, post_id=post.id, status="reviewed")
    purge.purge_deleted(db_session)
    assert {p.text for p in _all(db_session, PostModel)} == {"reply", "kept"}
    for model in (PostLike, PostSave, Repost, Slop, PostEdit):
        assert _all(db_session, model) == []
    assert reply.parent_post_id is None
    assert report.post_id is None
    assert sorted(erased_files) == ["https://b/1-480.webp", "https://b/1.png"]


def test_waits_for_the_time_and_for_open_reports(
    db_session, create_user, create_post, erased_files
):
    user = create_user(username="purge_wait")
    recent, reported = create_post(user=user), create_post(user=user)
    recent.deleted_at = int(time.time())
    reported.deleted_at = LONG_AGO
    _report(user, db_session, post_id=reported.id)
    purge.purge_deleted(db_session)
    assert len(_all(db_session, PostModel)) == 2


def test_erases_blogs(db_session, create_user):
    user = create_user(username="purge_blog")
    blog = BlogPost(
        user_id=user.id, slug="s", title="t", content_html="c", created_at=1, deleted_at=LONG_AGO
    )
    db_session.add(blog)
    db_session.commit()
    db_session.add(BlogView(blog_post_id=blog.id, view_timestamp=1))
    db_session.commit()
    purge.purge_deleted(db_session)
    assert _all(db_session, BlogPost) == _all(db_session, BlogView) == []
