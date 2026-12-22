"""Saved, as a library: your saves grouped by topic, each linked to the other
saves it connects to (a shared topic, or one quoting or answering the other)."""

from collections import Counter, defaultdict

from sqlalchemy.orm import Session

from app.auth.models import User
from app.posts.models import PostModel, PostSave, PostTopic

from .constants import LIBRARY_LIMIT, MAX_CONNECTIONS
from .excerpts import excerpt, live_posts
from .models import RecallCard
from .schema import Connection, LibraryResponse, SaveItem, TopicGroup


def _saves(user_id: int, db: Session) -> list[PostSave]:
    return (
        db.query(PostSave)
        .filter(PostSave.user_id == user_id)
        .order_by(PostSave.created_at.desc().nulls_last(), PostSave.id.desc())
        .limit(LIBRARY_LIMIT)
        .all()
    )


def _topics_by_post(post_ids: set[int], db: Session) -> dict[int, set[str]]:
    rows = db.query(PostTopic.post_id, PostTopic.topic).filter(PostTopic.post_id.in_(post_ids))
    topics: dict[int, set[str]] = defaultdict(set)
    for post_id, topic in rows:
        topics[post_id].add(topic)
    return topics


def _home_topic(topics: set[str], counts: Counter[str]) -> str | None:
    """The topic this save is filed under: the one most of your saves share."""
    if not topics:
        return None
    return min(topics, key=lambda topic: (-counts[topic], topic))


def _related(
    post: PostModel, saved: set[int], topics: dict[int, set[str]], by_topic: dict[str, list[int]]
) -> list[int]:
    """Other saves this one connects to: quote/reply links first, then shared topics."""
    post_id = int(post.id)
    parent = post.parent_post_id
    linked = [int(parent)] if parent is not None and parent in saved else []
    sharing = (other for topic in sorted(topics.get(post_id, set())) for other in by_topic[topic])
    ordered: dict[int, None] = dict.fromkeys([*linked, *sharing])
    ordered.pop(post_id, None)
    return list(ordered)[:MAX_CONNECTIONS]


def library(user: User, db: Session) -> LibraryResponse:
    saves = _saves(int(user.id), db)
    posts = live_posts({int(save.post_id) for save in saves}, db)
    saves = [save for save in saves if int(save.post_id) in posts]
    saved = set(posts)
    topics = _topics_by_post(saved, db)
    counts = Counter(topic for post_topics in topics.values() for topic in post_topics)
    by_topic: dict[str, list[int]] = defaultdict(list)
    for save in saves:
        for topic in sorted(topics.get(int(save.post_id), ())):
            by_topic[topic].append(int(save.post_id))
    coming_back = {
        row.post_id for row in db.query(RecallCard.post_id).filter_by(user_id=int(user.id))
    }

    def item(save: PostSave) -> SaveItem:
        post, username = posts[int(save.post_id)]
        related = _related(post, saved, topics, by_topic)
        return SaveItem(
            post_id=post.id,
            excerpt=excerpt(str(post.text)),
            author_username=username,
            saved_at=save.created_at or 0,
            coming_back=post.id in coming_back,
            connects_to=[
                Connection(post_id=i, excerpt=excerpt(str(posts[i][0].text))) for i in related
            ],
        )

    groups: dict[str | None, list[SaveItem]] = defaultdict(list)
    for save in saves:
        groups[_home_topic(topics.get(int(save.post_id), set()), counts)].append(item(save))
    other = groups.pop(None, [])
    ordered = sorted(groups.items(), key=lambda pair: (-len(pair[1]), pair[0]))
    return LibraryResponse(
        topics=[TopicGroup(topic=topic, saves=items) for topic, items in ordered], other=other
    )
