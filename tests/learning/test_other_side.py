"""From the other side (app/learning/other_side.py): a good post from the far side
of the agreement axis, at most one a day, and nothing when nothing qualifies."""

import pytest

from app.blocks.models import Block
from app.community_notes.constants import NoteStatus
from app.community_notes.models import CommunityNote
from app.learning import other_side
from app.learning.other_side import Axis
from app.posts.models import PostLike, Slop

LONG = (
    "The council's own figures show the bus lane cut journey times by four minutes, "
    "but footfall on the high street fell over the same months. Both things can be "
    "true; the question is which one we're willing to pay for, and who pays it."
)


@pytest.fixture(autouse=True)
def fresh_axis():
    other_side._axis_cache.clear()
    yield
    other_side._axis_cache.clear()


class Camps:
    """Two groups of readers who each like their own side's authors and push back on
    the other's: enough for the fit to find one axis."""

    def __init__(self, create_user, create_post, auth_header, db):
        self.db, self.create_post = db, create_post
        self.users = {}
        for name in ("me", "a1", "a2", "a3", "b1", "b2", "b3", "west", "east"):
            self.users[name] = create_user(username=name)
        self.head = auth_header("me")
        west = [create_post(self.users["west"], text=f"west {n}") for n in range(4)]
        east = [create_post(self.users["east"], text=f"east {n}") for n in range(4)]
        for reader in ("me", "a1", "a2", "a3"):
            self._like(reader, west)
            self._push_back(reader, east[0])
        for reader in ("b1", "b2", "b3"):
            self._like(reader, east)
            self._push_back(reader, west[0])
        db.commit()

    def _like(self, reader, posts):
        for post in posts:
            self.db.add(PostLike(user_id=self.users[reader].id, post_id=post.id))

    def _push_back(self, reader, post):
        reply = self.create_post(
            self.users[reader], text="not sure", is_reply=True, parent_post_id=post.id
        )
        reply.reply_intent = "pushing_back"

    def east_post(self, text=LONG):
        post = self.create_post(self.users["east"], text=text)
        self.db.commit()
        return post


@pytest.fixture()
def camps(create_user, create_post, auth_header, db_session):
    return Camps(create_user, create_post, auth_header, db_session)


def _other(client, head, expect=200):
    resp = client.get("/learning/other-side", headers=head)
    assert resp.status_code == expect, resp.text
    return resp.json()["post"] if resp.content else None


def test_the_fit_puts_the_camps_on_opposite_sides(camps, db_session):
    axis = other_side.axis_for(1, db_session)
    me = axis.readers[camps.users["me"].id]
    assert me * axis.authors[camps.users["east"].id] < 0
    assert me * axis.authors[camps.users["west"].id] > 0


def test_a_substantive_post_from_the_other_side(client, camps):
    post = camps.east_post()
    got = _other(client, camps.head)
    assert got["id"] == post.id and got["text"] == LONG


def test_the_same_post_all_day(client, camps):
    camps.east_post()
    first = _other(client, camps.head)
    camps.east_post(text=LONG + " (a second, newer one)")
    other_side._axis_cache.clear()
    assert _other(client, camps.head)["id"] == first["id"]


@pytest.mark.parametrize("text", ["bus lanes are bad actually", "http is broken lol"])
def test_short_posts_without_a_source_dont_qualify(client, camps, text):
    camps.east_post(text=text)
    assert _other(client, camps.head) is None


def test_a_short_post_with_a_source_qualifies(client, camps):
    post = camps.east_post(text="footfall fell 6%: https://example.org/report")
    assert _other(client, camps.head)["id"] == post.id


@pytest.mark.parametrize("flag", ["warning", "slop", "note", "block", "ai"])
def test_nothing_flagged_or_blocked(client, camps, db_session, flag):
    post = camps.east_post()
    east = camps.users["east"]
    if flag == "warning":
        post.content_warning = "politics"
    elif flag == "slop":
        db_session.add(
            Slop(user_id=camps.users["b1"].id, post_id=post.id, reason="x", unix_timestamp=1)
        )
    elif flag == "note":
        db_session.add(
            CommunityNote(post_id=post.id, author_id=camps.users["b2"].id, text="context",
                          created_at=1, status=NoteStatus.HELPFUL, is_removed=False)
        )  # fmt: skip
    elif flag == "block":
        db_session.add(Block(blocker_id=east.id, blocked_id=camps.users["me"].id, created_at=1))
    else:
        post.ai_label = "ai_generated"
    db_session.commit()
    assert _other(client, camps.head) is None


def test_a_kept_pick_flagged_later_goes_away(client, camps, db_session):
    post = camps.east_post()
    assert _other(client, camps.head)["id"] == post.id
    post.content_warning = "politics"
    db_session.commit()
    assert _other(client, camps.head) is None


def test_own_side_never_shows(client, camps, create_post, db_session):
    create_post(camps.users["west"], text=LONG)
    db_session.commit()
    assert _other(client, camps.head) is None


def test_too_little_data_means_nothing(client, create_user, auth_header, create_post, db_session):
    create_user(username="new")
    create_post(create_user(username="someone"), text=LONG)
    db_session.commit()
    assert _other(client, auth_header("new")) is None


def test_fewer_like_this_stops_them(client, camps):
    camps.east_post()
    assert client.post("/learning/other-side/fewer", headers=camps.head).status_code == 204
    assert _other(client, camps.head) is None


def test_why_says_what_it_is_and_isnt(client, camps):
    why = client.get("/learning/other-side/why", headers=camps.head).json()["text"]
    assert "not because it's right" in why and why == why.lower()


def test_signed_out_gets_nothing(client):
    assert client.get("/learning/other-side").status_code == 401


def test_quotes_dont_qualify(client, camps, create_post, db_session):
    quoted = create_post(camps.users["b1"], text="something flagged, maybe")
    quote = camps.east_post()
    quote.parent_post_id = quoted.id
    db_session.commit()
    assert _other(client, camps.head) is None


def test_one_like_and_one_pushback_is_half_agreement(camps, create_post, db_session):
    east = camps.users["east"]
    pairs = other_side._agreement(db_session)
    me = camps.users["me"].id
    agree, total = pairs[(me, east.id)]
    assert total == 1 and agree == 0.0
    db_session.add(PostLike(user_id=me, post_id=create_post(east, text="ok fine").id))
    db_session.commit()
    assert other_side._agreement(db_session)[(me, east.id)] == (0.5, 2)


def test_likes_on_deleted_posts_dont_count(camps, db_session):
    from app.posts.models import PostModel

    west = camps.users["west"]
    for post in db_session.query(PostModel).filter(PostModel.user_id == west.id):
        post.deleted_at = 1
    db_session.commit()
    assert (camps.users["me"].id, west.id) not in other_side._agreement(db_session)


def test_signs_only_count_inside_ones_own_group():
    """Two groups that never touch can each flip sign freely: never match across."""
    axis = Axis(
        readers={1: 0.5},
        authors={10: -0.5, 20: -0.5},
        signals={1: 9},
        reach={1: 2, -11: 2, -21: 2},
        group={("r", 1): 0, ("a", 10): 0, ("a", 20): 1},
    )
    assert other_side._far_authors(1, axis) == [10]


def test_authors_need_more_than_one_reader():
    axis = Axis(
        readers={1: 0.5},
        authors={10: -0.5},
        signals={1: 9},
        reach={1: 2, -11: 1},
        group={("r", 1): 0, ("a", 10): 0},
    )
    assert other_side._far_authors(1, axis) == []


def test_nothing_yet_is_not_kept_so_a_later_fit_can_find_one(client, camps):
    assert _other(client, camps.head) is None
    post = camps.east_post()
    other_side._axis_cache.clear()  # the next hour's fit
    assert _other(client, camps.head)["id"] == post.id


def test_a_kept_pick_marked_blackpill_later_goes_away(client, camps, db_session):
    """Even for an adult who opted in: "from the other side" never shows blackpill."""
    post = camps.east_post()
    assert _other(client, camps.head)["id"] == post.id
    post.blackpill = "moderator"
    db_session.commit()
    assert _other(client, camps.head) is None
