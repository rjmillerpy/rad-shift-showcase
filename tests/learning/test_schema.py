"""Learning's request shapes: blank text means none, and lengths are capped."""

import pytest
from pydantic import ValidationError

from app.learning.constants import MAX_CALL_LENGTH, MAX_NOTE_LENGTH, MAX_QUESTION_LENGTH
from app.learning.schema import CallRequest, CardRequest, SettleRequest


@pytest.mark.parametrize(
    ("given", "kept"), [(None, None), ("", None), ("   ", None), (" why? ", "why?")]
)
def test_a_blank_question_means_no_question(given, kept):
    assert CardRequest(post_id=1, question=given).question == kept


@pytest.mark.parametrize(("given", "kept"), [("  ", None), (" it rained ", "it rained")])
def test_a_blank_settling_note_means_no_note(given, kept):
    assert SettleRequest(outcome="happened", note=given).note == kept


@pytest.mark.parametrize(
    "make",
    [
        lambda: CardRequest(post_id=1, question="q" * (MAX_QUESTION_LENGTH + 1)),
        lambda: SettleRequest(outcome="happened", note="n" * (MAX_NOTE_LENGTH + 1)),
        lambda: CallRequest(text="c" * (MAX_CALL_LENGTH + 1), due_at=1),
        lambda: CallRequest(text="", due_at=1),
        lambda: SettleRequest(outcome="maybe"),
        lambda: CallRequest(text="it'll rain", due_at=1, confidence="certain"),
    ],
    ids=["long question", "long note", "long call", "empty call", "bad outcome", "bad confidence"],
)
def test_rejects_what_the_contract_does_not_allow(make):
    with pytest.raises(ValidationError):
        make()
