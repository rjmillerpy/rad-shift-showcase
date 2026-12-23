"""Learning endpoints, under /learning (contract: Phase 3 API)."""

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.auth.models import User
from app.common.db import get_db
from app.common.deps import verified_user

from . import calls as call_service
from . import recall
from .clubs import my_clubs, start_club
from .group_views import groups_router
from .library import library
from .looking_back import looking_back
from .picks_views import picks_router
from .schema import (
    AnswerRequest,
    AnswerResponse,
    CallRequest,
    CallResponse,
    CallsResponse,
    CardRequest,
    CardResponse,
    ClubRequest,
    ClubResponse,
    ClubsResponse,
    LibraryResponse,
    LookingBackResponse,
    SettingsBody,
    SettingsResponse,
    SettleRequest,
    TodayResponse,
)
from .settings import delete_history, settings_for, update_settings

learning_router = APIRouter()
NO_CONTENT = 204


@learning_router.post("/cards")
def add_card(
    body: CardRequest, user: User = Depends(verified_user), db: Session = Depends(get_db)
) -> CardResponse:
    card = recall.make_card(user, body.post_id, body.question, db)
    return CardResponse.model_validate(card, from_attributes=True)


@learning_router.delete("/cards/{post_id}", status_code=NO_CONTENT)
def remove_card(
    post_id: int, user: User = Depends(verified_user), db: Session = Depends(get_db)
) -> Response:
    recall.drop_card(user, post_id, db)
    return Response(status_code=NO_CONTENT)


@learning_router.get("/today")
def todays_card(
    user: User = Depends(verified_user), db: Session = Depends(get_db)
) -> TodayResponse:
    return TodayResponse(card=recall.today(user, db))


@learning_router.post("/cards/{card_id}/answer")
def answer_card(
    card_id: int,
    body: AnswerRequest,
    user: User = Depends(verified_user),
    db: Session = Depends(get_db),
) -> AnswerResponse:
    return AnswerResponse(next_due_at=recall.answer(user, card_id, body.result, db))


@learning_router.get("/library")
def saved_library(
    user: User = Depends(verified_user), db: Session = Depends(get_db)
) -> LibraryResponse:
    return library(user, db)


@learning_router.post("/calls")
def add_call(
    body: CallRequest, user: User = Depends(verified_user), db: Session = Depends(get_db)
) -> CallResponse:
    return call_service.call_views([call_service.make_call(user, body, db)], db)[0]


@learning_router.get("/calls")
def list_calls(user: User = Depends(verified_user), db: Session = Depends(get_db)) -> CallsResponse:
    return call_service.my_calls(user, db)


@learning_router.post("/calls/{call_id}/settle")
def settle_call(
    call_id: int,
    body: SettleRequest,
    user: User = Depends(verified_user),
    db: Session = Depends(get_db),
) -> CallResponse:
    call = call_service.settle(user, call_id, body.outcome, body.note, db)
    return call_service.call_views([call], db)[0]


@learning_router.delete("/calls/{call_id}", status_code=NO_CONTENT)
def remove_call(
    call_id: int, user: User = Depends(verified_user), db: Session = Depends(get_db)
) -> Response:
    call_service.delete_call(user, call_id, db)
    return Response(status_code=NO_CONTENT)


@learning_router.get("/looking-back")
def my_looking_back(
    user: User = Depends(verified_user), db: Session = Depends(get_db)
) -> LookingBackResponse:
    return looking_back(user, db)


@learning_router.get("/settings")
def get_settings(
    user: User = Depends(verified_user), db: Session = Depends(get_db)
) -> SettingsResponse:
    return SettingsResponse.model_validate(settings_for(int(user.id), db), from_attributes=True)


@learning_router.put("/settings")
def put_settings(
    body: SettingsBody, user: User = Depends(verified_user), db: Session = Depends(get_db)
) -> SettingsResponse:
    row = update_settings(user, body.recall_on, body.record_activity, db)
    return SettingsResponse.model_validate(row, from_attributes=True)


@learning_router.delete("/history", status_code=NO_CONTENT)
def wipe_history(user: User = Depends(verified_user), db: Session = Depends(get_db)) -> Response:
    delete_history(user, db)
    return Response(status_code=NO_CONTENT)


@learning_router.post("/clubs")
def add_club(
    body: ClubRequest, user: User = Depends(verified_user), db: Session = Depends(get_db)
) -> ClubResponse:
    return start_club(user, body.post_id, db)


@learning_router.get("/clubs")
def list_clubs(
    post_id: int | None = None,
    user: User = Depends(verified_user),
    db: Session = Depends(get_db),
) -> ClubsResponse:
    return ClubsResponse(clubs=my_clubs(user, db, post_id=post_id))


# This month and the board, in group chats (Phase 4).
learning_router.include_router(groups_router)
learning_router.include_router(picks_router)
