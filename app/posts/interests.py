"""What the feed has learned you like, and why: the list behind "your topics".

Roadmap Phase 3, "Full control of your feed" (owner decided 2026-12-28: ready
for launch). The ranking already learns topics live from your latest
INTEREST_REACTIONS reactions of each kind (app/posts/tailoring.py); this shows
the same topics, with how many posts of each reaction kind put them there, and
your own level for each (preferred topics are "more", blocked are "block").
Nothing new is stored.
"""

from typing import Any

from sqlalchemy.orm import Session

from app.auth.models import User

from .tailoring import Tailoring, interests_of, learned_counts, reader_settings

# How each reaction kind reads in a reason ("you laughed at 2 posts ...").
WORDS = {"liked": "liked", "saved": "saved", "shared": "shared", "reposted": "reposted",
         "laughed": "laughed at"}  # fmt: skip


def reason(counts: dict[str, int]) -> str:
    """{"liked": 6, "saved": 2} → "you liked 6 posts and saved 2 about this"."""
    parts = [f"{WORDS.get(kind, kind)} {n}" for kind, n in counts.items() if n]
    if not parts:
        return "you added this yourself"
    first, *rest = parts
    kind, n = first.rsplit(" ", 1)
    head = f"{kind} {n} post{'s' if n != '1' else ''}"
    words = [head, *rest]
    joined = words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]
    return f"you {joined} about this"


def _level(topic: str, tailoring: Tailoring) -> str:
    """The topic's level as the ranking reads it (normalised, one level each)."""
    if topic in tailoring.blocked:
        return "block"
    if topic in tailoring.less:
        return "less"
    if topic in tailoring.preferred:
        return "more"
    return "normal"


def learned_interests(viewer: User, db: Session) -> list[dict[str, Any]]:
    """The topics the ranking uses, strongest first, each with its reason and level.

    The same list the ranking uses (app/posts/tailoring.interests_of): learned
    by the reader's rules, the kept list when frozen, nothing when manual,
    paused or with the algorithm off.
    """
    settings = reader_settings(viewer)
    tailoring = Tailoring.from_settings(settings)
    shares = interests_of(viewer, db)
    if not shares:
        return []
    counts = learned_counts(viewer, db) if tailoring.learns else {}
    empty = dict.fromkeys(tailoring.learn_from, 0)
    return [
        {
            "topic": topic,
            "strength": round(share, 3),
            "counts": counts.get(topic, empty),
            "reason": (
                reason(counts[topic]) if topic in counts else "kept from when you froze your list"
            ),
            "level": _level(topic, tailoring),
        }
        for topic, share in sorted(shares.items(), key=lambda item: (-item[1], item[0]))
    ]
