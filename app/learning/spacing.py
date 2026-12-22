"""When a recall card comes back next, after SM-2 (Wozniak, 1990), simplified
to two answers: "got it" stretches the gap by the card's ease, "not yet"
brings it back tomorrow and makes the card a little harder."""

from dataclasses import dataclass

from .constants import (
    DAY,
    EASE_DOWN,
    EASE_UP,
    FIRST_GOT_IT_DAYS,
    MAX_EASE,
    MAX_INTERVAL_DAYS,
    MIN_EASE,
    NOT_YET_DAYS,
    RecallResult,
)


@dataclass(frozen=True)
class Schedule:
    interval_days: float
    ease: float
    got_it_count: int


def next_schedule(current: Schedule, result: RecallResult) -> Schedule:
    """The card's schedule after this answer."""
    if result is RecallResult.GOT_IT:
        first = current.got_it_count == 0
        interval = FIRST_GOT_IT_DAYS if first else current.interval_days * current.ease
        return Schedule(
            interval_days=min(interval, MAX_INTERVAL_DAYS),
            ease=min(current.ease + EASE_UP, MAX_EASE),
            got_it_count=current.got_it_count + 1,
        )
    if result is RecallResult.NOT_YET:
        return Schedule(
            interval_days=NOT_YET_DAYS,
            ease=max(current.ease - EASE_DOWN, MIN_EASE),
            got_it_count=current.got_it_count,
        )
    # Another time: tomorrow, nothing learned either way.
    return Schedule(NOT_YET_DAYS, current.ease, current.got_it_count)


def due_after(answered_at: int, schedule: Schedule) -> int:
    return answered_at + round(schedule.interval_days * DAY)
