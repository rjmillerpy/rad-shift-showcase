"""Group chats: /groups."""

from .chats import router as groups_router
from .invites import router as _invites
from .messages import router as _messages
from .moderation import router as _moderation

# Into the chats' own router: a router serving "" (the list) can't be included in a bare one.
groups_router.include_router(_invites)
groups_router.include_router(_messages)
groups_router.include_router(_moderation)

__all__ = ["groups_router"]
