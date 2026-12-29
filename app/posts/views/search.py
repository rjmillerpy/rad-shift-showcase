"""Search endpoints: `/search/posts`, `/search/users`.

Each takes GET (the query in the address, kept for older pages) or POST (the
query in a JSON body). The site sends POST, so the words aren't in the request's
address. Ordinary searches are still in the page's own address, by design
(owner decision 2026-12-29, "mixed"); searches that show support are kept out of
it by the page (src/lib/supportPattern.ts).
"""

from fastapi import APIRouter, Depends, Header, Response
from sqlalchemy.orm import Session

from app.auth.models import User
from app.common.db import get_db
from app.common.deps import optional_user
from app.safety.support import ON_THEME_PATTERN, asks_for_method, support_for

from ..schema import (
    SearchPageResponse,
    SearchRequest,
    SupportPatternResponse,
    UserSearchResponse,
)
from ..search import search_posts_formatted, search_users
from .feeds import DEFAULT_PAGE_LIMIT

router = APIRouter()

# Search answers are never kept by the browser or a cache in between: a search
# can be about something private (app/safety/support.py stores nothing either).
_NO_STORE = {"Cache-Control": "no-store"}


@router.get("/search/support-pattern")
def support_pattern(response: Response) -> SupportPatternResponse:
    """The support test as a pattern, so the page can keep such searches out of its address."""
    # Never cached in between: the page keeps it 15 minutes from when it came.
    response.headers["Cache-Control"] = "no-store"
    return SupportPatternResponse(pattern=ON_THEME_PATTERN, flags="i")


@router.get("/search/posts")
def search_posts_endpoint(
    response: Response,
    q: str = "",
    offset: int = 0,
    limit: int = DEFAULT_PAGE_LIMIT,
    accept_language: str | None = Header(default=None),
    current_user: User | None = Depends(optional_user),
    db: Session = Depends(get_db),
) -> SearchPageResponse:
    """Matching posts; searches about suicide or self-harm get support first (app/safety)."""
    return _search_posts(response, q, offset, limit, accept_language, current_user, db)


@router.post("/search/posts")
def search_posts_by_body(
    body: SearchRequest,
    response: Response,
    accept_language: str | None = Header(default=None),
    current_user: User | None = Depends(optional_user),
    db: Session = Depends(get_db),
) -> SearchPageResponse:
    """The same search, its words in the body."""
    return _search_posts(
        response, body.q, body.offset, body.limit, accept_language, current_user, db
    )


def _search_posts(
    response: Response,
    q: str,
    offset: int,
    limit: int,
    accept_language: str | None,
    current_user: User | None,
    db: Session,
) -> SearchPageResponse:
    response.headers.update(_NO_STORE)
    query = q.strip()
    if not query:
        return SearchPageResponse(posts=[], has_more=False)
    support = support_for(query, accept_language)
    if support and support["results_withheld"]:
        return SearchPageResponse(posts=[], has_more=False, support=support)
    posts, has_more = search_posts_formatted(
        query,
        db,
        current_user=current_user,
        offset=offset,
        limit=limit,
    )
    return SearchPageResponse(posts=posts, has_more=has_more, support=support)


@router.get("/search/users")
def search_users_endpoint(
    response: Response,
    q: str = "",
    offset: int = 0,
    limit: int = DEFAULT_PAGE_LIMIT,
    db: Session = Depends(get_db),
) -> UserSearchResponse:
    """Matching accounts; a search asking how to hurt yourself gets none (as for posts)."""
    return _search_users(response, q, offset, limit, db)


@router.post("/search/users")
def search_users_by_body(
    body: SearchRequest, response: Response, db: Session = Depends(get_db)
) -> UserSearchResponse:
    """The same search, its words in the body."""
    return _search_users(response, body.q, body.offset, body.limit, db)


def _search_users(
    response: Response, q: str, offset: int, limit: int, db: Session
) -> UserSearchResponse:
    response.headers.update(_NO_STORE)
    query = q.strip()
    if not query or asks_for_method(query):
        return UserSearchResponse(users=[], has_more=False)
    users, has_more = search_users(query, db, offset=offset, limit=limit)
    return UserSearchResponse.model_validate({"users": users, "has_more": has_more})
