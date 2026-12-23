"""POST /analytics/page-views and /analytics/moments: the frontend's beacons.

The body is JSON sent as text/plain: navigator.sendBeacon can only send
"simple" requests, which skip the CORS preflight, so it can't set
Content-Type: application/json. The beacon carries no Authorization header,
so a view is never tied to an account.
"""

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.common.db import get_db

from .constants import MAX_BODY_BYTES
from .schema import AcceptedResponse, MomentBatch, PageViewBatch
from .service import Client, record_moments, record_page_views

analytics_router = APIRouter()


def _client(request: Request) -> Client:
    return Client(
        ip=request.client.host if request.client else "",
        user_agent=request.headers.get("user-agent", ""),
    )


async def _beacon_body(request: Request) -> bytes:
    body = await request.body()
    if len(body) > MAX_BODY_BYTES:
        raise HTTPException(status_code=413, detail="Too many events in one batch")
    return body


@analytics_router.post("/page-views")
async def page_views(request: Request, db: Session = Depends(get_db)) -> AcceptedResponse:
    body = await _beacon_body(request)
    try:
        batch = PageViewBatch.model_validate_json(body)
    except ValidationError as err:
        raise HTTPException(status_code=422, detail='Expected {"paths": [...]}') from err
    # Off the event loop: the session does blocking database I/O.
    accepted = await run_in_threadpool(record_page_views, batch.paths, _client(request), db)
    return AcceptedResponse(accepted=accepted)


@analytics_router.post("/moments")
async def moments(request: Request, db: Session = Depends(get_db)) -> AcceptedResponse:
    body = await _beacon_body(request)
    try:
        batch = MomentBatch.model_validate_json(body)
    except ValidationError as err:
        raise HTTPException(status_code=422, detail='Expected {"moments": [...]}') from err
    pairs = [(m.moment.value, m.mode) for m in batch.moments]
    accepted = await run_in_threadpool(record_moments, pairs, _client(request), db)
    return AcceptedResponse(accepted=accepted)
