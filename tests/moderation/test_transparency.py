"""Anyone can see how moderation is used."""

import time

from app.admin.models import AdminAction
from app.moderation.models import Appeal


def test_the_report_counts_what_people_were_told(client, create_user, db_session):
    boss, who = create_user(username="boss", is_admin=True), create_user(username="who")
    at = int(time.time())
    rows = [
        ("delete_post", "spam", who.id, at), ("delete_post", "spam", who.id, at),
        ("suspend_user", "threats", who.id, at), ("set_ai_label", None, who.id, at),
        ("delete_post", "spam", who.id, 1_000),  # too long ago
        ("review_report_dismiss", None, None, at),  # nobody was acted on
    ]  # fmt: skip
    made = [
        AdminAction(
            admin_user_id=boss.id, action_type=kind, target_type="x", target_id=1, rule=rule,
            affected_user_id=affected, unix_timestamp=when,
        )
        for kind, rule, affected, when in rows
    ]  # fmt: skip
    db_session.add_all(made)
    db_session.flush()
    for action, status, same in ((made[0], "overturned", False), (made[1], "upheld", True),
                                 (made[2], "pending", False)):  # fmt: skip
        db_session.add(
            Appeal(action_id=action.id, user_id=who.id, text="x", status=status, created_at=at,
                   same_moderator=same)
        )  # fmt: skip
    db_session.commit()
    body = client.get("/moderation/transparency").json()
    by_rule = {row["label"]: row["count"] for row in body["by_rule"]}
    assert body["actions"] == 4 and by_rule["Spam"] == 2 and by_rule["Scams"] == 0
    assert sum(by_rule.values()) == 4
    assert {r["label"]: r["count"] for r in body["by_action"]}["Your post was removed"] == 2
    assert [body[k] for k in ("appeals", "appeals_waiting", "appeals_overturned",
                              "appeals_by_same_moderator")] == [3, 1, 1, 1]  # fmt: skip
    assert "boss" not in str(body) and "who" not in str(body)
