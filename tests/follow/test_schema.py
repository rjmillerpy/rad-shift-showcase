"""Response shapes for the follow endpoints (app/follow/schema.py)."""

import pytest
from pydantic import ValidationError

from app.follow.schema import FollowedUser, FollowingResponse


def test_a_following_page():
    page = FollowingResponse(
        users=[FollowedUser(username="bob", profile_picture_url=None)], has_more=True
    )
    assert page.model_dump() == {
        "users": [{"username": "bob", "profile_picture_url": None}],
        "has_more": True,
    }


def test_responses_are_frozen():
    page = FollowingResponse(users=[], has_more=False)
    with pytest.raises(ValidationError):
        page.has_more = True
