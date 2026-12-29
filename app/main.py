"""FastAPI app factory: lifespan, CORS, request logs, metrics, tracing, JWT error handling, router registration."""

import asyncio
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.common.admission import AdmissionMiddleware
from app.common.auth_jwt import AuthJWTException

from .account.deletion import tidy
from .amble.avatar.views import amble_avatar_router
from .amble.content import bindings as amble_bindings
from .amble.content.views import amble_content_router
from .auth.views import auth_router
from .avatar.views import avatar_router
from .blocks.views import blocks_router
from .blog.views import blog_router
from .common.config import Config
from .common.db import create_tables, engine
from .common.route_templates import RouteTemplates
from .community_notes.views import community_notes_router
from .dm.views import dm_router
from .engagement import producer as post_events
from .flags import service as flags
from .follow.views import follow_router
from .generators.scheduler import scheduler_enabled, start_scheduler, stop_scheduler
from .generators.views import generator_router
from .groups.janitor import Janitor
from .groups.views import groups_router
from .health.views import health_router
from .integrity.coordination import detect_hourly as detect_coordination
from .integrity.views import integrity_router
from .learning.views import learning_router
from .logs.constants import REQUEST_ID_HEADER
from .logs.middleware import RequestLogMiddleware
from .media import worker as media_results
from .metrics.middleware import MetricsMiddleware
from .metrics.service import METRICS_PATH, REQUEST_METRICS, metrics_enabled
from .metrics.views import metrics_router
from .moderation.views import moderation_router
from .notifications.views import notifications_router
from .onboarding.views import onboarding_router
from .plugins import edition
from .posts.candidates import forget_old_seen
from .posts.views import posts_router
from .profile.views import profile_router
from .ratelimit.deps import enforce_rate_limits
from .realtime.hub import hub
from .realtime.listener import listener
from .realtime.views import realtime_router
from .security.headers import SecurityHeadersMiddleware
from .security.views import security_router
from .stories.views import stories_router
from .tracing import setup as tracing
from .tracing.constants import OTLP_ENDPOINT_ENV_VAR, SERVICE_NAME_ENV_VAR
from .trends.views import trends_router
from .web_analytics.context import AnalyticsContextMiddleware
from .web_analytics.views import analytics_router
from .widgets.views import widget_router

logger = logging.getLogger(__name__)

# Hourly: erase what people deleted (posts, blogs, accounts), once its waiting time is over.
janitor = Janitor(tidy, detect_coordination, forget_old_seen)

# One per process (None when tracing is off): spans are batched, and the
# lifespan flushes the last batch on shutdown.
TRACER_PROVIDER = tracing.tracer_provider(
    os.getenv(OTLP_ENDPOINT_ENV_VAR), os.getenv(SERVICE_NAME_ENV_VAR)
)

# Sent when an auth error carries no message of its own.
DEFAULT_AUTH_ERROR_DETAIL = "Invalid or expired token"


# (router, prefix) pairs — one row per domain. Adding a new domain is a one-line change.
# The edition (app/plugins.py) adds its own after these.
_ROUTERS: list[tuple] = [
    (auth_router, "/auth"),
    (integrity_router, "/integrity"),
    (security_router, "/security"),
    (profile_router, "/profile"),
    (onboarding_router, "/onboarding"),
    (posts_router, "/posts"),
    (follow_router, "/follow"),
    (blog_router, "/blog"),
    (stories_router, "/stories"),
    (blocks_router, "/blocks"),
    (realtime_router, "/realtime"),
    (notifications_router, "/notifications"),
    (dm_router, "/dm"),
    (groups_router, "/groups"),
    (moderation_router, "/moderation"),
    (avatar_router, "/avatar"),
    (amble_avatar_router, "/amble/avatar"),
    (amble_content_router, "/amble/content"),
    (widget_router, "/widgets"),
    (generator_router, "/generators"),
    (trends_router, "/trends"),
    (community_notes_router, "/notes"),
    (learning_router, "/learning"),
    (analytics_router, "/analytics"),
    (health_router, "/health"),
]


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    flags.configure()
    if scheduler_enabled():
        start_scheduler()
        logger.info("Generator scheduler started")
    if media_results.start():
        logger.info("Polling the media results queue")
    if post_events.start():
        logger.info("Publishing post events to Kafka")
    hub.bind_loop(asyncio.get_running_loop())
    if listener.start():
        logger.info("Listening for live events")
    janitor.start()
    try:
        yield
    finally:
        janitor.stop()
        listener.stop()
        post_events.stop()
        media_results.stop()
        stop_scheduler()
        logger.info("Generator scheduler stopped")
        flags.shutdown()
        if TRACER_PROVIDER is not None:
            TRACER_PROVIDER.shutdown()


def _authjwt_exception_handler(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    """Turn a JWT error into a JSON response.

    app.common.auth_jwt decides the status and the client-safe message
    (401 for a missing or expired token, which is what sends the frontend
    to the login page; 422 for an invalid one). This only renders them.
    """
    if not isinstance(exc, AuthJWTException):  # registered only for AuthJWTException
        raise exc
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.message or DEFAULT_AUTH_ERROR_DETAIL},
    )


def create_app() -> FastAPI:
    # Every request passes the rate limits first (app/ratelimit/).
    # The interactive API docs and the OpenAPI file map every endpoint: off
    # unless API_DOCS=1 (local development and the browser tests set it).
    docs = os.getenv("API_DOCS", "") == "1"
    app = FastAPI(
        lifespan=_lifespan,
        dependencies=[Depends(enforce_rate_limits)],
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
    )
    # Full route templates for the rate limits, built on the first request.
    app.state.route_templates = RouteTemplates()

    app.add_exception_handler(AuthJWTException, _authjwt_exception_handler)

    # Starlette runs the last-added middleware first (outermost).
    # Innermost: requests queue here for a database slot, after the request
    # log, CORS and metrics have seen them, so a 503 is logged, timed and
    # carries CORS headers (app/common/admission.py).
    app.add_middleware(AdmissionMiddleware)
    if metrics_enabled():
        # Wraps the app and times every request that reaches it; CORS
        # preflights are answered outside it, by CORSMiddleware.
        app.add_middleware(MetricsMiddleware, metrics=REQUEST_METRICS)
        app.include_router(metrics_router, prefix=METRICS_PATH)
        logger.info("Request metrics enabled at %s", METRICS_PATH)
    # Inside the request log, outside the routes: engagements recorded deep in
    # app/posts/toggles.py read the reader's feed mode and client from it.
    app.add_middleware(AnalyticsContextMiddleware)
    # Outside the metrics middleware, so its id is bound before anything
    # else logs; inside CORS, so even its 500s carry the CORS headers.
    # Security headers on every response, errors included (app/security/headers.py).
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestLogMiddleware)
    # Added last, so it is outermost: every response, including an error
    # raised by any other middleware, carries the CORS headers. Inside
    # another middleware, that middleware's failures would reach the browser
    # as a misleading CORS error.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=Config.ALLOWED_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        # Lets the frontend read the id to show it in an error message.
        expose_headers=[REQUEST_ID_HEADER],
    )

    create_tables()
    logger.info("Database tables ensured")
    amble_bindings.preload()

    routers = [*_ROUTERS, *edition().routers]
    for router, prefix in routers:
        app.include_router(router, prefix=prefix)
    logger.info("Registered %d routers", len(routers))

    # Last, after every middleware and router (see app/tracing/setup.py).
    tracing.instrument(app, engine, TRACER_PROVIDER)
    return app


app = create_app()
