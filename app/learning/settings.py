"""A person's learning switches, and wiping their looking-back record."""

from sqlalchemy.orm import Session

from app.auth.models import User

from .models import Call, LearningSettings, RecallAnswer


def settings_for(user_id: int, db: Session) -> LearningSettings:
    """Their settings row, or an unsaved one holding the defaults."""
    row = db.get(LearningSettings, user_id)
    return row or LearningSettings(user_id=user_id, recall_on=True, record_activity=True)


def update_settings(
    user: User, recall_on: bool, record_activity: bool, db: Session
) -> LearningSettings:
    row = db.get(LearningSettings, user.id)
    if row is None:
        row = LearningSettings(user_id=user.id)
        db.add(row)
    row.recall_on = recall_on
    row.record_activity = record_activity
    db.commit()
    return row


def delete_history(user: User, db: Session) -> None:
    """Forget what looking back shows: answers and settled calls. Cards and
    open calls stay, so things still come back."""
    db.query(RecallAnswer).filter(RecallAnswer.user_id == user.id).delete()
    db.query(Call).filter(Call.user_id == user.id, Call.settled_at.is_not(None)).delete()
    db.commit()
