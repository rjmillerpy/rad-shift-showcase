"""What happens to learning rows when an account is erased: theirs go, and
other people's cards and calls on their posts are cleaned up."""

import time

from app.account.deletion import erase_account
from app.learning.models import Call, LearningSettings, RecallAnswer, RecallCard


def _learning_rows(db, user_id):
    return [
        db.query(model).filter(model.user_id == user_id).count()
        for model in (RecallCard, RecallAnswer, Call, LearningSettings)
    ]


def test_erasing_a_reader_erases_their_learning(db_session, reader, post):
    user, _ = reader
    now = int(time.time())
    db_session.add_all(
        [
            RecallCard(user_id=user.id, post_id=post.id, created_at=now, due_at=now),
            RecallAnswer(user_id=user.id, post_id=post.id, result="got_it", at=now),
            Call(user_id=user.id, text="it'll flood", created_at=now, due_at=now + 60),
            LearningSettings(user_id=user.id),
        ]
    )
    db_session.commit()

    erase_account(user, db_session)

    assert _learning_rows(db_session, user.id) == [0, 0, 0, 0]


def test_erasing_an_author_cleans_up_other_peoples_cards_and_calls(
    db_session, reader, author, post
):
    user, _ = reader
    now = int(time.time())
    db_session.add_all(
        [
            RecallCard(user_id=user.id, post_id=post.id, created_at=now, due_at=now),
            Call(
                user_id=user.id,
                text="it'll flood",
                created_at=now,
                due_at=now + 60,
                post_id=post.id,
            ),
        ]
    )
    db_session.commit()

    erase_account(author, db_session)

    assert db_session.query(RecallCard).count() == 0
    call = db_session.query(Call).one()
    assert (call.user_id, call.post_id) == (user.id, None)
