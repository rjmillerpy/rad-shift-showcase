"""Looking back: your own private record of what came back, what stuck and
which calls you settled. Never shown to anyone else; no score."""

import time

from sqlalchemy.orm import Session

from app.auth.models import User

from .calibration import Settled, calibration
from .calls import call_views
from .constants import LOOKBACK_LIMIT, LOOKBACK_SECONDS, RecallResult
from .excerpts import excerpt, live_posts
from .models import Call, RecallAnswer, RecallCard
from .schema import Calibration, CameBack, LookingBackResponse, Stuck


def _answers(user_id: int, since: int, db: Session) -> list[RecallAnswer]:
    return (
        db.query(RecallAnswer)
        .filter(RecallAnswer.user_id == user_id, RecallAnswer.at >= since)
        .order_by(RecallAnswer.at.desc())
        .limit(LOOKBACK_LIMIT)
        .all()
    )


def _all_settled(user_id: int, db: Session) -> list[Call]:
    return (
        db.query(Call)
        .filter(Call.user_id == user_id, Call.settled_at.is_not(None))
        .order_by(Call.settled_at.desc())
        .all()
    )


def looking_back(user: User, db: Session) -> LookingBackResponse:
    since = int(time.time()) - LOOKBACK_SECONDS
    answers = _answers(int(user.id), since, db)
    posts = live_posts({answer.post_id for answer in answers}, db)
    questions = dict(
        db.query(RecallCard.post_id, RecallCard.question).filter(RecallCard.user_id == int(user.id))
    )
    shown = [answer for answer in answers if answer.post_id in posts]
    settled = _all_settled(int(user.id), db)
    count = calibration(
        [Settled(c.confidence, c.outcome or "", c.settled_at or 0) for c in settled]
    )
    recent = [call for call in settled if (call.settled_at or 0) >= since][:LOOKBACK_LIMIT]
    return LookingBackResponse(
        came_back=[
            CameBack(post_id=a.post_id, excerpt=excerpt(str(posts[a.post_id][0].text)), at=a.at)
            for a in shown
        ],
        stuck=[
            Stuck(
                post_id=a.post_id,
                question=questions.get(a.post_id),
                excerpt=excerpt(str(posts[a.post_id][0].text)),
                at=a.at,
            )
            for a in shown
            if a.result == RecallResult.GOT_IT
        ],
        settled=call_views(recent, db),
        calibration=Calibration(**count.__dict__) if count else None,
    )
