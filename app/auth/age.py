"""Ages from birthdates.

RadShift is for people 14 and up (owner's call 2026-12-24; COPPA alone would
allow 13),
and anything that puts you with strangers needs 18+ (decided 2026-12-13).
A typed birthdate is a claim, not proof: features with strangers will also
need an age check before launch. Ages are shown as ranges, never exactly.
"""

from datetime import UTC, date, datetime

MIN_SIGNUP_AGE = 14
ADULT_AGE = 18
OLDEST_AGE = 120
AGE_RANGES = ((14, 17), (18, 24), (25, 30), (31, 40), (41, 50), (51, 65), (66, OLDEST_AGE))

TOO_YOUNG = f"You must be {MIN_SIGNUP_AGE} or older to use RadShift"
BIRTHDATE_REQUIRED = f"Enter your birthdate: RadShift is for people {MIN_SIGNUP_AGE} and over"
NOT_A_BIRTHDATE = "That isn't a real birthdate"


def today() -> date:
    return datetime.now(UTC).date()


def age_on(birthdate: date, on: date) -> int:
    return on.year - birthdate.year - ((on.month, on.day) < (birthdate.month, birthdate.day))


def birthdate_problem(birthdate: date, on: date | None = None) -> str | None:
    """Why this birthdate can't be used, or None."""
    age = age_on(birthdate, on or today())
    if birthdate > (on or today()) or age > OLDEST_AGE:
        return NOT_A_BIRTHDATE
    if age < MIN_SIGNUP_AGE:
        return TOO_YOUNG
    return None


def age_range(birthdate: date | None, on: date | None = None) -> str | None:
    """'25–30' style, or None when unknown."""
    if birthdate is None:
        return None
    age = age_on(birthdate, on or today())
    for low, high in AGE_RANGES:
        if low <= age <= high:
            return f"{low}–{high}" if high < OLDEST_AGE else f"{low}+"
    return None


def is_adult(birthdate: date | None, on: date | None = None) -> bool:
    return birthdate is not None and age_on(birthdate, on or today()) >= ADULT_AGE
