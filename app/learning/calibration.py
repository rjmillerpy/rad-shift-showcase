"""How often your calls came true at the confidence you gave them, as a plain
count for one sentence ("when you said 'pretty sure,' it happened 7 of the
last 10 times"). Never a score."""

from collections import Counter
from dataclasses import dataclass

from .constants import (
    CALIBRATION_MIN_AT_LEVEL,
    CALIBRATION_MIN_SETTLED,
    CALIBRATION_WINDOW,
    Outcome,
)

SCORED = {Outcome.HAPPENED, Outcome.DIDNT}


@dataclass(frozen=True)
class Settled:
    confidence: str | None
    outcome: str
    settled_at: int


@dataclass(frozen=True)
class Count:
    confidence: str
    happened: int
    total: int


def calibration(calls: list[Settled]) -> Count | None:
    """The count for the confidence you used most, over its last
    CALIBRATION_WINDOW calls; None until there's enough to mean something."""
    scored = [call for call in calls if call.outcome in SCORED and call.confidence]
    if len(scored) < CALIBRATION_MIN_SETTLED:
        return None
    uses = Counter(call.confidence for call in scored)
    confidence, used = min(uses.items(), key=lambda pair: (-pair[1], pair[0]))
    if used < CALIBRATION_MIN_AT_LEVEL:
        return None
    newest = sorted(
        (call for call in scored if call.confidence == confidence),
        key=lambda call: call.settled_at,
        reverse=True,
    )[:CALIBRATION_WINDOW]
    happened = sum(1 for call in newest if call.outcome == Outcome.HAPPENED)
    return Count(confidence=str(confidence), happened=happened, total=len(newest))
