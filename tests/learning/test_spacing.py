"""Tests for app/learning/spacing.py."""

import pytest

from app.learning.constants import (
    DAY,
    FIRST_GOT_IT_DAYS,
    MAX_EASE,
    MAX_INTERVAL_DAYS,
    MIN_EASE,
    NOT_YET_DAYS,
    START_EASE,
    RecallResult,
)
from app.learning.spacing import Schedule, due_after, next_schedule

NEW = Schedule(interval_days=0.0, ease=START_EASE, got_it_count=0)


def test_first_got_it_waits_three_days():
    after = next_schedule(NEW, RecallResult.GOT_IT)
    assert (after.interval_days, after.got_it_count) == (FIRST_GOT_IT_DAYS, 1)
    assert after.ease == pytest.approx(START_EASE + 0.1)


def test_later_got_its_stretch_the_gap_by_the_ease():
    after = next_schedule(Schedule(3.0, 2.5, 1), RecallResult.GOT_IT)
    assert after.interval_days == pytest.approx(7.5)


def test_not_yet_comes_back_tomorrow_and_lowers_the_ease():
    after = next_schedule(Schedule(10.0, 2.5, 2), RecallResult.NOT_YET)
    assert after == Schedule(NOT_YET_DAYS, pytest.approx(2.3), 2)


def test_another_time_changes_nothing_but_the_date():
    assert next_schedule(Schedule(10.0, 2.0, 2), RecallResult.ANOTHER_TIME) == Schedule(
        NOT_YET_DAYS, 2.0, 2
    )


@pytest.mark.parametrize(
    ("start", "result", "field", "bound"),
    [
        (Schedule(100.0, MAX_EASE, 5), RecallResult.GOT_IT, "interval_days", MAX_INTERVAL_DAYS),
        (Schedule(100.0, MAX_EASE, 5), RecallResult.GOT_IT, "ease", MAX_EASE),
        (Schedule(1.0, MIN_EASE, 0), RecallResult.NOT_YET, "ease", MIN_EASE),
    ],
)
def test_bounds_hold(start, result, field, bound):
    assert getattr(next_schedule(start, result), field) == pytest.approx(bound)


def test_due_after_counts_whole_seconds():
    assert due_after(1_000, Schedule(1.5, 2.5, 1)) == 1_000 + round(1.5 * DAY)
