"""From the other side: now and then, a good post from someone a reader usually
disagrees with.

Who disagrees with whom comes from the community-notes fit
(app/community_notes/scoring.py) on reader→author agreement: a like, laugh,
save or reaction on a live post is agreement; a live reply marked "pushing
back" is disagreement. Each reader-author pair is one observation, the share
of their signals that agreed. The fit places readers and authors on one axis
with no labels; an author on the far side from the reader is "the other side".

A sign means nothing across groups of people who never touch (each group's
signs can flip freely), so readers are only matched with authors in their own
connected group, and both need enough distinct counterparts. Only substantive,
unflagged, original posts qualify; when nothing does, the slot stays empty.

The fit runs at most once an hour per process, under a lock (it's pure
Python: pairs × epochs), and a reader's pick, once found, is kept for the day,
so later requests are a lookup. "Nothing yet" isn't kept: someone who only
started reacting today can get one after the next hour's fit. Nothing about anyone's place on the axis is stored or shown.
"""

import hashlib
import random
import re
import threading
import typing
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, cast

from sqlalchemy import ColumnElement, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Query, Session, aliased

from app.auth.models import User
from app.blocks.service import blocked_either_way
from app.community_notes.constants import NoteStatus
from app.community_notes.models import CommunityNote
from app.community_notes.scoring import Rating, agreement_axis
from app.posts.feeds import get_single_post_formatted
from app.posts.models import PostLaugh, PostLike, PostReaction, PostSave, Slop
from app.posts.models import PostModel as Post
from app.posts.schema import PostResponse
from app.posts.serializer import by_active_authors

from .constants import (
    OTHER_SIDE_EPOCHS,
    OTHER_SIDE_FEWER_DAYS,
    OTHER_SIDE_MAX_PAIRS,
    OTHER_SIDE_MIN_CHARS,
    OTHER_SIDE_MIN_FACTOR,
    OTHER_SIDE_MIN_SIGNALS,
    OTHER_SIDE_RECENT_DAYS,
)
from .picks_models import OtherSideShown
from .together import now

DAY = 86_400
HOUR = 3_600
SIGNAL_DAYS = 90
PUSHING_BACK = "pushing_back"
# A reader needs this many distinct authors, and an author this many distinct readers.
MIN_COUNTERPARTS = 2
# Look at this many of the most liked qualifying posts, then pick among the first few.
LOOK_AT = 50
SHORTLIST = 5
SOURCE = re.compile(r"https?://[^\s/]+\.[^\s]+")
WHY = (
    "people who like what you usually like tend to disagree with this author. "
    "it's here because it's substantive, not because it's right."
)


@dataclass(frozen=True)
class Axis:
    readers: dict[int, float]
    authors: dict[int, float]
    signals: dict[int, int]  # agreement signals each reader gave
    reach: dict[int, int]  # distinct counterparts: readers by id, authors by -id - 1
    group: dict[tuple[str, int], int]  # ("r"|"a", id) -> connected group


_axis_cache: dict[int, Axis] = {}
_axis_lock = threading.Lock()


def todays_post(me: User, db: Session) -> PostResponse | None:
    settings = typing.cast(dict[str, typing.Any] | None, me.algo_settings) or {}
    if settings.get("no_algorithm") or not settings.get("other_side", True):
        return None  # switched off in Settings → Algorithm
    today = now() // DAY
    row = db.get(OtherSideShown, me.id)
    if _quiet(row):
        return None
    if row is not None and row.day >= today:
        return _still_fine(row.post_id, me, db)
    post_id = _choose(me, today, axis_for(now() // HOUR, db), db)
    if post_id is None:
        return None  # nothing yet: not kept, so the next hour's fit can find one
    if not _keep(int(me.id), today, post_id, db):
        db.expire_all()
        row = db.get(OtherSideShown, me.id)  # another tab got there first: use its pick
        if _quiet(row):
            return None
        post_id = row.post_id if row is not None and row.day == today else None
    return _still_fine(post_id, me, db)


def fewer(me: User, db: Session) -> None:
    until = now() + OTHER_SIDE_FEWER_DAYS * DAY
    for _ in range(2):  # a second try if another request made the row meanwhile
        row = db.get(OtherSideShown, me.id)
        if row is None:
            db.add(OtherSideShown(user_id=int(me.id), day=now() // DAY, fewer_until=until))
        else:
            row.fewer_until = until
        try:
            db.commit()
            return
        except IntegrityError:
            db.rollback()


def _quiet(row: OtherSideShown | None) -> bool:
    return row is not None and row.fewer_until is not None and row.fewer_until > now()


def _keep(user_id: int, today: int, post_id: int | None, db: Session) -> bool:
    """Store today's pick unless a newer one is already there. False if we lost a race."""
    row = db.get(OtherSideShown, user_id)
    if row is None:
        db.add(OtherSideShown(user_id=user_id, day=today, post_id=post_id))
    elif row.day < today:
        row.day, row.post_id = today, post_id
    else:
        return False
    try:
        db.commit()
        return True
    except IntegrityError:
        db.rollback()
        return False


def axis_for(hour: int, db: Session) -> Axis:
    """The hour's fit, made once per process on the first request that needs it."""
    with _axis_lock:
        if hour not in _axis_cache:
            fitted = _fit(db)
            _axis_cache.clear()
            _axis_cache[hour] = fitted
        return _axis_cache[hour]


def _fit(db: Session) -> Axis:
    pairs = _agreement(db)
    ratings = [Rating(rater_id=r, note_id=a, value=v) for (r, a), (v, _) in pairs.items()]
    readers, authors = agreement_axis(ratings, OTHER_SIDE_EPOCHS)
    signals: dict[int, int] = defaultdict(int)
    reach: dict[int, int] = defaultdict(int)
    for (reader, author), (_, n) in pairs.items():
        signals[reader] += n
        reach[reader] += 1
        reach[-author - 1] += 1
    return Axis(readers, authors, dict(signals), dict(reach), _groups(list(pairs)))


def _live(post: Any) -> ColumnElement[bool]:
    return cast(
        ColumnElement[bool],
        post.deleted_at.is_(None) & post.removed_at.is_(None) & post.is_draft.is_(False),
    )


def _agreement(db: Session) -> dict[tuple[int, int], tuple[float, int]]:
    """(reader, author) -> (share of signals that agreed, signals), the busiest pairs."""
    since = now() - SIGNAL_DAYS * DAY
    tally: dict[tuple[int, int], list[int]] = defaultdict(lambda: [0, 0])  # [agree, total]
    for model in (PostLike, PostLaugh, PostSave, PostReaction):
        rows: list[Any] = (
            db.query(model.user_id, Post.user_id, func.count())
            .join(Post, Post.id == model.post_id)
            .filter(_since(Post, since), _live(Post), model.user_id != Post.user_id)
            .group_by(model.user_id, Post.user_id)
            .all()
        )
        for reader, author, n in rows:
            pair = tally[(int(reader), int(author))]
            pair[0] += int(n)
            pair[1] += int(n)
    parent = aliased(Post)
    pushback: list[Any] = (
        db.query(Post.user_id, parent.user_id, func.count())
        .join(parent, parent.id == Post.parent_post_id)
        .filter(
            Post.reply_intent == PUSHING_BACK,
            Post.is_reply.is_(True),
            _since(Post, since),
            _live(Post),
            _live(parent),
            Post.user_id != parent.user_id,
        )
        .group_by(Post.user_id, parent.user_id)
        .all()
    )
    for reader, author, n in pushback:
        tally[(int(reader), int(author))][1] += int(n)
    busiest = sorted(tally.items(), key=lambda kv: -kv[1][1])[:OTHER_SIDE_MAX_PAIRS]
    return {pair: (agree / total, total) for pair, (agree, total) in busiest}


def _groups(pairs: list[tuple[int, int]]) -> dict[tuple[str, int], int]:
    """Connected groups of the reader-author graph (union-find)."""
    parent: dict[tuple[str, int], tuple[str, int]] = {}

    def root(node: tuple[str, int]) -> tuple[str, int]:
        parent.setdefault(node, node)
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    for reader, author in pairs:
        parent[root(("r", reader))] = root(("a", author))
    roots: dict[tuple[str, int], int] = {}
    return {node: roots.setdefault(root(node), len(roots)) for node in list(parent)}


def _since(model: Any, when: int) -> ColumnElement[bool]:
    return cast(ColumnElement[bool], model.unix_timestamp >= when)


def _far_authors(me: int, axis: Axis) -> list[int]:
    mine = axis.readers.get(me)
    if mine is None or abs(mine) < OTHER_SIDE_MIN_FACTOR:
        return []
    if axis.signals.get(me, 0) < OTHER_SIDE_MIN_SIGNALS:
        return []
    if axis.reach.get(me, 0) < MIN_COUNTERPARTS:
        return []
    my_group = axis.group.get(("r", me))
    return [
        author
        for author, theirs in axis.authors.items()
        if author != me
        and theirs * mine < 0
        and abs(theirs) >= OTHER_SIDE_MIN_FACTOR
        and axis.reach.get(-author - 1, 0) >= MIN_COUNTERPARTS
        and axis.group.get(("a", author)) == my_group
    ]


def _choose(me: User, today: int, axis: Axis, db: Session) -> int | None:
    hidden = blocked_either_way(int(me.id), db)
    far = [a for a in _far_authors(int(me.id), axis) if a not in hidden]
    if not far:
        return None
    rows: list[Any] = _qualifying(far, db).order_by(Post.likes.desc(), Post.id).limit(LOOK_AT).all()
    shortlist = [post_id for post_id, text in rows if _substantive(text)][:SHORTLIST]
    if not shortlist:
        return None
    seed = hashlib.sha256(f"{me.id}|{today}".encode()).digest()
    return random.Random(seed).choice(shortlist)  # nosec B311 - a daily pick, not security


def _substantive(text: str | None) -> bool:
    if not text:
        return False
    return len(text) >= OTHER_SIDE_MIN_CHARS or SOURCE.search(text) is not None


def _qualifying(authors: list[int], db: Session) -> Query[Any]:
    """Recent, published, original posts with nothing against them."""
    noted = db.query(CommunityNote.post_id).filter(
        CommunityNote.status == NoteStatus.HELPFUL, CommunityNote.is_removed.is_(False)
    )
    slopped: Query[Any] = db.query(Slop.post_id)
    return by_active_authors(cast(Query[Post], db.query(Post.id, Post.text))).filter(
        Post.user_id.in_(authors),
        _since(Post, now() - OTHER_SIDE_RECENT_DAYS * DAY),
        _live(Post),
        Post.is_reply.is_(False),
        Post.parent_post_id.is_(None),  # no quotes: what they quote isn't checked here
        Post.content_warning.is_(None),
        Post.ai_label.is_(None),
        Post.blackpill.is_(None),  # never, whatever the reader chose
        Post.id.not_in(noted),
        Post.id.not_in(slopped),
    )


def _still_fine(post_id: int | None, me: User, db: Session) -> PostResponse | None:
    """The kept pick, unless it's been removed, noted or flagged since."""
    if post_id is None:
        return None
    author = db.query(Post.user_id).filter(Post.id == post_id).scalar()
    if author is None or author in blocked_either_way(int(me.id), db):
        return None
    row = _qualifying([author], db).filter(Post.id == post_id).first()
    if row is None or not _substantive(row[1]):
        return None
    return get_single_post_formatted(post_id, db=db, current_user=me)
