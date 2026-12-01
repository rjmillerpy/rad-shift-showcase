"""The "of the day" entries (app/widgets/of_the_day_data.py)."""

import pytest

from app.widgets import of_the_day_data as data

SETS = {n: getattr(data, n) for n in ("WORDS", "QUOTES", "FACTS", "RIDDLES", "JOKES", "QUESTIONS")}


@pytest.mark.parametrize("entries", SETS.values(), ids=SETS.keys())
def test_a_months_worth_with_no_repeats_or_blanks(entries):
    assert len(entries) == 30
    assert len({main for main, _ in entries}) == 30
    assert all(main.strip() and more.strip() for main, more in entries)
