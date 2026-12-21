"""Ranking is what readers set: who wrote a post doesn't move it.

A guard against hidden boosts (roadmap: Integrity against manipulation). An
admin's post, or RadShift's own, ranks by the same engagement as anyone's.
"""

import time

import pytest

from app.posts.feeds import get_algo_posts_formatted


@pytest.mark.parametrize("favoured", ["admin", "ordinary"])
def test_more_likes_rank_higher_whoever_wrote_it(db_session, create_user, create_post, favoured):
    admin = create_user(username="boss", is_admin=True)
    person = create_user(username="someone")
    # Two days old: past the hour in which your own new post stays on top.
    when = int(time.time()) - 2 * 86_400
    by_admin = create_post(admin, text="from the top", unix_timestamp=when)
    by_person = create_post(person, text="from below", unix_timestamp=when)
    more, fewer = (by_admin, by_person) if favoured == "admin" else (by_person, by_admin)
    more.likes, fewer.likes = 5, 4
    db_session.commit()

    for viewer in (None, admin, person):
        posts, _ = get_algo_posts_formatted(db_session, viewer)
        ids = [p.id for p in posts]
        assert ids.index(more.id) < ids.index(fewer.id), (favoured, viewer)
