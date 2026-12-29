"""No runs of bleak posts: a feed page keeps them a few slots apart.

Decided 2026-12-28 (before launch). A post counts as bleak when its content
warning names suicide, self-harm, depression, hopelessness or similar, or
when it is marked blackpill. One that would land too close to another moves
further down the page. Applies in every feed, whatever the reader's
algorithm settings, because it is a safety rule, not a preference: it runs
last, after the reader's own ordering (their posts on top, author runs).
"""

import re
import typing
from collections.abc import Callable

from app.posts.models import PostModel

# Slots between two bleak posts on one page.
BLEAK_GAP = 4
_BLEAK_WARNING = re.compile(
    r"suicid|self[- ]?harm|self[- ]?injur|depress|hopeless|despair|grief|"
    r"eating disorder|overdose|death|dying|abuse|trauma|blackpill",
    re.IGNORECASE,
)


def is_bleak(post: PostModel) -> bool:
    """Bleak itself, or quoting a bleak post (the quote shows on the card too)."""
    return _bleak_itself(post) or _quotes_bleak(post)


def _bleak_itself(post: PostModel) -> bool:
    if getattr(post, "blackpill", None) is not None:
        return True
    warning = typing.cast(str | None, getattr(post, "content_warning", None))
    return bool(warning and _BLEAK_WARNING.search(warning))


def _quotes_bleak(post: PostModel) -> bool:
    if getattr(post, "parent_post_id", None) is None:
        return False
    parent = getattr(post, "parent_post", None)
    return parent is not None and _bleak_itself(parent)


# Within the first LOOKBACK_PAGES pages, earlier pages are replayed exactly from
# the top (every one was served the same way), so spacing is exact. Deeper in,
# the page before is taken at its worst ending over every way it could have
# started: the seam is still safe, but a page then and there may get a narrower
# gap inside it than it could have had. Exact at any depth would need the
# spacing state carried in the page cursor (an API change, not made).
LOOKBACK_PAGES = 10


def _fits(ordinary: int, bleak: int, since: int, gap: int) -> bool:
    """Whether `bleak` more posts can still be kept `gap` apart by `ordinary` ones.

    `since` is how many ordinary posts followed the last bleak one placed.
    """
    if bleak == 0:
        return True
    return ordinary >= max(0, gap - since) + gap * (bleak - 1)


def space_bleak(posts: list[PostModel], since: int = BLEAK_GAP) -> list[PostModel]:
    """Reorder one page so ordinary posts sit between bleak ones: BLEAK_GAP of them.

    Never removes a post, so paging stays exact: a page is always the same
    posts, only reordered. `since` is how many ordinary posts are known to
    have come right before this page. Keeps the ranking's order as far as it
    can, looking ahead so a bleak post moves up when waiting would leave too
    few ordinary posts for the rest. A page too bleak for the full gap gets
    the widest gap it can fit.
    """
    bleak = [p for p in posts if is_bleak(p)]
    if not bleak or (len(bleak) == 1 and since >= BLEAK_GAP):
        return posts
    ordinary = [p for p in posts if not is_bleak(p)]
    gap = next(g for g in range(BLEAK_GAP, -1, -1) if _fits(len(ordinary), len(bleak), since, g))
    position = {id(p): n for n, p in enumerate(posts)}
    ordered: list[PostModel] = []
    while ordinary or bleak:
        can_bleak = bool(bleak) and since >= gap
        bleak_first = can_bleak and (
            not ordinary or position[id(bleak[0])] < position[id(ordinary[0])]
        )
        must_bleak = can_bleak and not _fits(len(ordinary) - 1, len(bleak), since + 1, gap)
        if bleak_first or must_bleak or not ordinary:
            ordered.append(bleak.pop(0))
            since = 0
        else:
            ordered.append(ordinary.pop(0))
            since += 1
    return ordered


def _tail(posts: list[PostModel], since: int) -> int:
    """How many ordinary posts end this page, counting on from `since` if none is bleak."""
    for n, post in enumerate(reversed(posts)):
        if is_bleak(post):
            return n
    return since + len(posts)


def space_page(
    page: list[PostModel],
    before: list[list[PostModel]],
    from_start: bool,
    arrange: Callable[[list[PostModel]], list[PostModel]] | None = None,
) -> list[PostModel]:
    """Space a page so no run forms at the seam with the page before it.

    `before` is up to LOOKBACK_PAGES earlier pages as ranked, oldest first;
    `from_start` says they begin at the top of the feed. Each is put through
    `arrange` (the feed's own reordering, if any), as the reader saw it.
    Pages are still exactly the same posts: nothing moves between them.
    """
    shown = arrange if arrange else (lambda posts: posts)
    if from_start:
        since = BLEAK_GAP
        for earlier in before:
            since = _tail(space_bleak(shown(earlier), since), since)
    elif before:
        last = shown(before[-1])
        since = min(_tail(space_bleak(last, d), d) for d in range(BLEAK_GAP + 1))
    else:
        since = 0
    return space_bleak(shown(page), since)


def pages_before[T](items: list[T], offset: int, limit: int) -> tuple[list[list[T]], bool]:
    """The ranked pages before the one at `offset`, oldest first, and whether they start the feed.

    An offset that isn't a whole number of pages means the page size changed:
    the earlier pages' edges can't be known, so none are given (the safe floor).
    A change to a size that divides the offset (20, then 10) isn't seen, so its
    seam can be narrower. Accepted (review, 12-29): every screen keeps one page
    size for a whole feed and starts again from the top when it changes, so only
    a hand-made API call meets it, and spacing is a wellbeing rule, not access.
    """
    if offset % limit:
        return [], False
    start = max(0, offset - LOOKBACK_PAGES * limit)
    earlier = items[start:offset]
    return [earlier[i : i + limit] for i in range(0, len(earlier), limit)], start == 0
