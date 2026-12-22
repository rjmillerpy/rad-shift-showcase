"""Tests for app/learning/calibration.py."""

from app.learning.calibration import Count, Settled, calibration


def _calls(confidence, happened, didnt, start=0):
    outcomes = ["happened"] * happened + ["didnt"] * didnt
    return [Settled(confidence, outcome, start + i) for i, outcome in enumerate(outcomes)]


def test_nothing_until_ten_calls_are_settled():
    assert calibration(_calls("pretty_sure", 6, 3)) is None


def test_counts_the_confidence_used_most_over_its_last_ten():
    calls = _calls("pretty_sure", 7, 3, start=100) + _calls("maybe", 1, 1)
    assert calibration(calls) == Count(confidence="pretty_sure", happened=7, total=10)


def test_only_the_newest_ten_at_that_confidence_count():
    old_misses = _calls("probably", 0, 5, start=0)
    new_hits = _calls("probably", 10, 0, start=100)
    assert calibration(old_misses + new_hits) == Count("probably", 10, 10)


def test_unclear_and_unrated_calls_dont_count():
    calls = (
        _calls("maybe", 4, 4)
        + [Settled(None, "happened", 1)] * 5
        + [Settled("maybe", "unclear", 1)] * 5
    )
    assert calibration(calls) is None


def test_needs_five_at_one_confidence():
    calls = _calls("maybe", 2, 2) + _calls("probably", 2, 2) + _calls("pretty_sure", 1, 1)
    assert calibration(calls) is None
