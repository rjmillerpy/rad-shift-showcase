"""Learning's limits hold the promises made to people: rare, gentle, and private."""

from app.learning import constants as c


def test_spacing_stays_within_its_bounds():
    assert c.MIN_EASE <= c.START_EASE <= c.MAX_EASE
    assert c.NOT_YET_DAYS < c.FIRST_GOT_IT_DAYS < c.MAX_INTERVAL_DAYS
    assert c.SHOWN_FOR_SECONDS < c.DAY  # one question a day, never two


def test_calibration_waits_for_enough_settled_calls():
    assert c.CALIBRATION_MIN_SETTLED == 10
    assert c.CALIBRATION_MIN_AT_LEVEL <= c.CALIBRATION_WINDOW


def test_choices_are_the_ones_the_screens_offer():
    assert [r.value for r in c.RecallResult] == ["got_it", "not_yet", "another_time"]
    assert [o.value for o in c.Outcome] == ["happened", "didnt", "unclear", "later"]
    assert [x.value for x in c.Confidence] == ["maybe", "probably", "pretty_sure"]


def test_the_open_calls_message_names_the_limit():
    assert str(c.MAX_OPEN_CALLS) in c.TOO_MANY_CALLS
