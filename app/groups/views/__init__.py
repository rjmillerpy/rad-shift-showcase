"""Group chats: /groups."""

from .chats import router as groups_router
from .gatherings import router as _gatherings
from .invites import router as _invites
from .messages import router as _messages
from .moderation import router as _moderation
from .play import router as _play
from .tools import router as _tools

# Into the chats' own router: a router serving "" (the list) can't be included in a bare one.
groups_router.include_router(_invites)
groups_router.include_router(_messages)
groups_router.include_router(_moderation)
groups_router.include_router(_tools)
groups_router.include_router(_gatherings)
groups_router.include_router(_play)

__all__ = ["groups_router"]
