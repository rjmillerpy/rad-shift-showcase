"""No runs of bleak posts on a feed page (app/safety/bleak.py)."""

from types import SimpleNamespace

import pytest

from app.safety.bleak import BLEAK_GAP, is_bleak, space_bleak


def _post(n, warning=None):
    return SimpleNamespace(id=n, content_warning=warning)


def test_bleak_by_its_warning():
    assert is_bleak(_post(1, "Suicide mention"))
    assert is_bleak(_post(1, "depression"))
    assert not is_bleak(_post(1, "spoilers"))
    assert not is_bleak(_post(1))


def test_bleak_posts_move_apart_and_none_are_dropped():
    page = [_post(1, "self-harm"), _post(2, "grief"), _post(3, "death"), *map(_post, range(4, 13))]
    spaced = space_bleak(page)
    assert sorted(p.id for p in spaced) == sorted(p.id for p in page)
    slots = [i for i, p in enumerate(spaced) if is_bleak(p)]
    assert all(b - a > BLEAK_GAP for a, b in zip(slots, slots[1:], strict=False))


def test_page_with_one_bleak_post_keeps_its_order():
    page = [_post(1), _post(2, "suicide"), _post(3)]
    assert space_bleak(page) == page


def test_too_few_ordinary_posts_keeps_every_post_as_far_apart_as_it_can():
    # Paging stays exact (Codex review 2026-12-28): nothing leaves the page.
    page = [_post(1, "suicide"), _post(2, "grief"), _post(3)]
    assert [p.id for p in space_bleak(page)] == [1, 3, 2]


class TestInTheFeed:
    def test_algo_feed_spaces_bleak_posts(
        self, client, create_user, create_post, auth_header, db_session
    ):
        author = create_user(username="bleak_author")
        now = 1_800_000_000
        for n in range(17):  # a full page of 20
            create_post(user=author, text=f"ordinary {n}", unix_timestamp=now - 100 + n)
        for n in range(3):  # the newest, so the feed would put them together at the top
            heavy = create_post(user=author, text=f"heavy {n}", unix_timestamp=now + n)
            heavy.content_warning = "suicide"
        db_session.commit()
        create_user(username="bleak_reader")
        posts = client.get("/posts/algo", headers=auth_header("bleak_reader")).json()["posts"]
        slots = [i for i, p in enumerate(posts) if p.get("content_warning")]
        assert len(slots) == 3
        assert all(b - a > BLEAK_GAP for a, b in zip(slots, slots[1:], strict=False))

    def test_newest_first_feeds_space_them_too(
        self, client, create_user, create_post, auth_header, db_session
    ):
        from app.auth.models import followers

        author = create_user(username="bleak_author2")
        reader = create_user(username="bleak_reader2")
        now = 1_800_000_000
        for n in range(17):
            create_post(user=author, text=f"ordinary {n}", unix_timestamp=now - 100 + n)
        for n in range(3):
            heavy = create_post(user=author, text=f"heavy {n}", unix_timestamp=now + n)
            heavy.content_warning = "suicide"
        db_session.execute(followers.insert().values(follower_id=reader.id, followed_id=author.id))
        reader.algo_settings = {"no_algorithm": True}
        db_session.commit()
        for path in ("/posts/", "/posts/following", "/posts/algo"):
            posts = client.get(path, headers=auth_header("bleak_reader2")).json()["posts"]
            slots = [i for i, p in enumerate(posts) if p.get("content_warning")]
            assert len(slots) == 3, path
            assert all(b - a > BLEAK_GAP for a, b in zip(slots, slots[1:], strict=False)), path


def _page(kinds):
    from types import SimpleNamespace

    return [
        SimpleNamespace(
            id=n,
            content_warning="suicide" if k == "b" else None,
            blackpill=None,
            parent_post_id=None,
        )
        for n, k in enumerate(kinds)
    ]


def _shape(posts):
    return "".join("b" if p.content_warning else "o" for p in posts)


@pytest.mark.parametrize(
    ("kinds", "want"),
    [("oooobb", "boooob"), ("bboooo", "boooob"), ("obbooooo", "oboooobo"),
     ("bbbooooo", "booboobo"), ("oooo", "oooo")],
)  # fmt: skip
def test_spacing_looks_ahead(kinds, want):
    from app.safety.bleak import space_bleak

    assert _shape(space_bleak(_page(kinds))) == want


def test_blackpill_counts_as_bleak():
    from types import SimpleNamespace

    from app.safety.bleak import is_bleak

    assert is_bleak(SimpleNamespace(content_warning=None, blackpill="author"))


def test_pages_stay_exact_and_spaced_across_the_seam():
    from app.safety.bleak import pages_before, space_page

    ranked = _page("bobooooobbooooooooobbbooooooooooooobooo" * 2)
    pages, offset, limit = [], 0, 10
    while offset < len(ranked):
        pages.append(
            space_page(ranked[offset : offset + limit], *pages_before(ranked, offset, limit))
        )
        offset += limit
    flat = [p for page in pages for p in page]
    assert sorted(p.id for p in flat) == [p.id for p in ranked]  # nothing lost or repeated
    for n, page in enumerate(pages):
        assert {p.id for p in page} == {p.id for p in ranked[n * limit : (n + 1) * limit]}
    shape = _shape(flat)
    assert "bb" not in shape


def test_a_quote_of_a_bleak_post_counts():
    from types import SimpleNamespace

    from app.safety.bleak import is_bleak

    parent = SimpleNamespace(content_warning="suicide", blackpill=None)
    quote = SimpleNamespace(content_warning=None, blackpill=None, parent_post_id=1,
                            parent_post=parent)  # fmt: skip
    assert is_bleak(quote)


def test_three_pages_keep_their_state():
    """Codex's case: OOOOB, BOOOO, BOOOO in pages of five must not end in a run."""
    from app.safety.bleak import pages_before, space_page

    ranked = _page("oooobbooooboooo")
    shown = []
    for offset in (0, 5, 10):
        shown += space_page(ranked[offset : offset + 5], *pages_before(ranked, offset, 5))
    shape = _shape(shown)
    slots = [i for i, c in enumerate(shape) if c == "b"]
    assert all(b - a > 4 for a, b in zip(slots, slots[1:], strict=False)), shape


def test_five_pages_never_lose_the_seam():
    """Codex's fourth-review case: OOBOO then four BOOOO pages of five."""
    from app.safety.bleak import pages_before, space_page

    ranked = _page("ooboo" + "boooo" * 4)
    shown = []
    for offset in range(0, len(ranked), 5):
        page = space_page(ranked[offset : offset + 5], *pages_before(ranked, offset, 5))
        assert {p.id for p in page} == {p.id for p in ranked[offset : offset + 5]}
        shown += page
    slots = [i for i, c in enumerate(_shape(shown)) if c == "b"]
    assert all(b - a > 4 for a, b in zip(slots, slots[1:], strict=False)), _shape(shown)


@pytest.mark.parametrize("seed", range(40))
def test_random_feeds_keep_every_seam(seed):
    import random

    from app.safety.bleak import pages_before, space_page

    rng = random.Random(seed)
    limit = rng.choice([5, 10, 20])
    ranked = _page("".join(rng.choice("oooooob") for _ in range(limit * 8)))
    shown = []
    for offset in range(0, len(ranked), limit):
        shown += space_page(ranked[offset : offset + limit], *pages_before(ranked, offset, limit))
    assert sorted(p.id for p in shown) == [p.id for p in ranked]
    shape = _shape(shown)
    slots = [i for i, c in enumerate(shape) if c == "b"]
    feasible_everywhere = all(
        shape.count("b", o, o + limit) * 5 <= limit for o in range(0, len(shape), limit)
    )
    if feasible_everywhere:
        assert all(b - a > 4 for a, b in zip(slots, slots[1:], strict=False)), shape


@pytest.mark.parametrize("seed", range(200))
def test_every_seam_is_safe_however_the_page_before_started(seed):
    """Deep in a feed the floor holds for any starting state of the page before."""
    import random

    from app.safety.bleak import BLEAK_GAP, space_page

    rng = random.Random(seed)
    limit = rng.choice([5, 10, 20])
    prev = _page("".join(rng.choice("ooooob") for _ in range(limit)))
    page = _page("".join(rng.choice("ooooob") for _ in range(limit)))
    shown_next = space_page(page, [prev], from_start=False)
    first = next((n for n, p in enumerate(shown_next) if p.content_warning), None)
    if first is None or _shape(page).count("b") * 5 > limit:
        return
    from app.safety.bleak import space_bleak

    for d in range(BLEAK_GAP + 1):  # however the page before was shown
        shown_prev = space_bleak(prev, d)
        tail = next((n for n, p in enumerate(reversed(shown_prev)) if p.content_warning), d + limit)
        assert tail + first >= BLEAK_GAP, (seed, d, _shape(shown_prev), _shape(shown_next))


@pytest.mark.parametrize("limit", [9, 11, 13])
def test_codex_six_page_case_keeps_every_seam(limit):
    """Fifth review: an ordinary page, four BB+ordinary pages, then B+ordinary."""
    from app.safety.bleak import pages_before, space_page

    pages = ["o" * limit] + ["bb" + "o" * (limit - 2)] * 4 + ["b" + "o" * (limit - 1)]
    ranked = _page("".join(pages))
    shown = []
    for offset in range(0, len(ranked), limit):
        shown += space_page(ranked[offset : offset + limit], *pages_before(ranked, offset, limit))
    slots = [i for i, c in enumerate(_shape(shown)) if c == "b"]
    assert all(b - a > 4 for a, b in zip(slots, slots[1:], strict=False)), _shape(shown)


def test_a_changed_page_size_gets_the_safe_floor():
    """Sixth review: offset 11 at limit 10 can't know where earlier pages ended."""
    from app.safety.bleak import BLEAK_GAP, pages_before, space_bleak, space_page

    ranked = _page("oooooooo" + "bb" + "o" + "boooooooooo")
    assert pages_before(ranked, 11, 10) == ([], False)
    page = space_page(ranked[11:21], *pages_before(ranked, 11, 10))
    assert _shape(page).index("b") >= BLEAK_GAP
    assert space_bleak(ranked[11:21], 0) == page
