"""/onboarding: the steps right after sign-up (app/onboarding/service.py)."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth.models import User
from app.common.db import get_db
from app.common.deps import required_user

from .schema import InterestsOut, PicksIn, SuggestionsOut, TopicsOut
from .service import popular_topics, save_interests, suggestions

onboarding_router = APIRouter()


@onboarding_router.get("/topics")
def topics(_: User = Depends(required_user), db: Session = Depends(get_db)) -> TopicsOut:
    """Topics to pick from: the most posted about lately."""
    return TopicsOut(topics=popular_topics(db))


@onboarding_router.put("/interests")
def interests(
    body: PicksIn, user: User = Depends(required_user), db: Session = Depends(get_db)
) -> InterestsOut:
    """Your picks become your "more" topics (Settings → Algorithm)."""
    return InterestsOut(preferred_categories=save_interests(user, body.cleaned(), db))


@onboarding_router.post("/suggestions")
def suggest(
    body: PicksIn, user: User = Depends(required_user), db: Session = Depends(get_db)
) -> SuggestionsOut:
    """Accounts to follow from your picks, within your age group."""
    return SuggestionsOut.model_validate({"accounts": suggestions(user, body.cleaned(), db)})
