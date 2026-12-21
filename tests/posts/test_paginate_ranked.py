"""Ranking ids before loading posts gives exactly the old pages (app/posts/feeds.py).

paginate_ranked exists for speed: sorting whole rows by score spilled to disk and
grew with the number of posts. It must not change what anyone sees.
"""

import time

import pytest

from app.common.utils import paginate
from app.posts.feeds import algo_ranked_query, paginate_ranked, visible_to


@pytest.fixture()
def feed(db_session, create_user, create_post):
    authors = [create_user(username=f"author{n}") for n in range(4)]
    now = int(time.time())
    posts = []
    for n in range(23):
        # Ties on likes and on age, so the tie-breaks are compared too.
        post = create_post(authors[n % 4], text=f"post {n}", unix_timestamp=now - (n // 3) * 50_000)
        post.likes, post.reposts, post.saves = n % 5, n % 3, n % 2
        posts.append(post)
    create_post(authors[0], text="a reply", is_reply=True, parent_post_id=posts[0].id)
    create_post(authors[1], text="a draft", is_draft=True)
    db_session.commit()
    return authors


@pytest.mark.parametrize("viewer_index", [None, 0, 3])
@pytest.mark.parametrize(("offset", "limit"), [(0, 20), (0, 5), (5, 5), (20, 20), (40, 20)])
def test_pages_match_the_whole_row_query(db_session, feed, viewer_index, offset, limit):
    viewer = None if viewer_index is None else feed[viewer_index]

    def query():
        return visible_to(algo_ranked_query(db_session, viewer), viewer, db_session)

    old, old_more = paginate(query(), offset, limit)
    new, new_more = paginate_ranked(query(), offset, limit)

    assert [p.id for p in new] == [p.id for p in old]
    assert new_more == old_more
    assert all(p.user is not None for p in new)


def test_replies_and_drafts_stay_out(db_session, feed):
    posts, _ = paginate_ranked(
        visible_to(algo_ranked_query(db_session, None), None, db_session), 0, 50
    )

    assert {p.text for p in posts}.isdisjoint({"a reply", "a draft"})
    assert len(posts) == 23
