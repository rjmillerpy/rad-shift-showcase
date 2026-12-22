"""published_post_or_404: one published post by an active author, or a 404."""

import pytest
from fastapi import HTTPException

from app.posts.lookup import POST_NOT_FOUND, published_post_or_404


def test_returns_a_published_post(db_session, create_user, create_post):
    post = create_post(create_user(username="author"), text="here")

    assert published_post_or_404(post.id, db_session).id == post.id


@pytest.mark.parametrize("hide", ["draft", "banned_author", "missing"])
def test_404s_what_readers_cannot_open(db_session, create_user, create_post, hide):
    author = create_user(username="author")
    post = create_post(author, text="here", is_draft=hide == "draft")
    if hide == "banned_author":
        author.is_banned = True
        db_session.commit()
    post_id = post.id + 1 if hide == "missing" else post.id

    with pytest.raises(HTTPException) as caught:
        published_post_or_404(post_id, db_session)

    assert (caught.value.status_code, caught.value.detail) == (404, POST_NOT_FOUND)
