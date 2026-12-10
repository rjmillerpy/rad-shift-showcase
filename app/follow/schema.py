"""Response shapes for the follow endpoints."""

from app.common.schema import FrozenModel


class FollowedUser(FrozenModel):
    username: str
    profile_picture_url: str | None


class FollowingResponse(FrozenModel):
    users: list[FollowedUser]
    has_more: bool  # more match than were returned: type more of the name
