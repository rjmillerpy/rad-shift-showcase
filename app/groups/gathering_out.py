"""What a poll or event shows each reader (kept apart so the message list can use it)."""

from typing import Any

from sqlalchemy.orm import Session

from .access import now
from .constants import KIND_EVENT, KIND_POLL, RSVP_TOTALS_FROM
from .models import GroupEvent, GroupMessage, GroupPoll, GroupPollBallot, GroupRsvp


def poll_out(poll: GroupPoll, ballots: list[GroupPollBallot], me_id: int) -> dict[str, Any]:
    closed = poll.cancelled_at is not None or poll.closes_at <= now()
    mine = next((b.choice for b in ballots if b.user_id == me_id), None)
    totals = None
    if closed and poll.cancelled_at is None:
        totals = [sum(1 for b in ballots if b.choice == i) for i in range(len(poll.options))]
    return {
        "options": list(poll.options), "closes_at": poll.closes_at, "closed": closed,
        "cancelled": poll.cancelled_at is not None, "my_choice": mine, "totals": totals,
    }  # fmt: skip


def event_out(event: GroupEvent, rsvps: list[GroupRsvp], me_id: int, host: bool) -> dict[str, Any]:
    mine = next((r for r in rsvps if r.user_id == me_id), None)
    totals = None
    if host and len(rsvps) >= RSVP_TOTALS_FROM:
        totals = {a: sum(1 for r in rsvps if r.answer == a) for a in ("going", "maybe")}
    return {
        "title": event.title, "starts_at": event.starts_at, "ends_at": event.ends_at,
        "time_zone": event.time_zone, "location": event.location,
        "changed_at": event.changed_at, "change_note": event.change_note,
        "cancelled": event.cancelled_at is not None, "over": event.ends_at <= now(),
        "my_answer": mine.answer if mine else None, "reconfirm": bool(mine and mine.reconfirm),
        "host_totals": totals,
    }  # fmt: skip


def extras(me_id: int, rows: list[GroupMessage], db: Session) -> dict[int, dict[str, Any]]:
    """Poll and event details for the messages on a page, keyed by message id."""
    polls_ids = [m.id for m in rows if m.kind == KIND_POLL]
    event_ids = [m.id for m in rows if m.kind == KIND_EVENT]
    out: dict[int, dict[str, Any]] = {}
    if polls_ids:
        ballots: dict[int, list[GroupPollBallot]] = {}
        for b in db.query(GroupPollBallot).filter(GroupPollBallot.poll_id.in_(polls_ids)).all():
            ballots.setdefault(int(b.poll_id), []).append(b)
        for poll in db.query(GroupPoll).filter(GroupPoll.message_id.in_(polls_ids)).all():
            out[int(poll.message_id)] = {
                "poll": poll_out(poll, ballots.get(int(poll.message_id), []), me_id)
            }
    if event_ids:
        senders = {m.id: m.sender_id for m in rows}
        answers: dict[int, list[GroupRsvp]] = {}
        for r in db.query(GroupRsvp).filter(GroupRsvp.event_id.in_(event_ids)).all():
            answers.setdefault(int(r.event_id), []).append(r)
        for event in db.query(GroupEvent).filter(GroupEvent.message_id.in_(event_ids)).all():
            key = int(event.message_id)
            out[key] = {
                "event": event_out(event, answers.get(key, []), me_id, senders.get(key) == me_id)
            }
    return out
