"""Widget API endpoints."""

import contextlib
import os
from pathlib import Path as FilePath
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from fastapi.responses import FileResponse, HTMLResponse, Response
from sqlalchemy.orm import Session

from app.auth.models import User
from app.auth.sessions import read_token, require_token
from app.common.auth_jwt import AuthJWT, AuthJWTException
from app.common.config import Config
from app.common.db import get_db
from app.common.deps import optional_user, require_admin
from app.common.utils import get_user, require_active
from app.flags.constants import Flag
from app.flags.service import is_enabled
from app.widgets import storage
from app.widgets.compiler import compile_multi_panel, compile_to_html
from app.widgets.constants import (
    ERROR_ASSET_NOT_FOUND,
    FREEDOOM_ASSET_CACHE_SECONDS,
    MAX_SANDBOX_TIME_LIMIT_SECONDS,
    SANDBOX_TIME_LIMIT_SECONDS,
    WIDGET_STORAGE_KEY_PATTERN,
)
from app.widgets.executor import execute_python, execute_sql
from app.widgets.freedoom_catalog import ASSETS as FREEDOOM_ASSETS
from app.widgets.sandbox import BROWSER_OS_COMBOS
from app.widgets.schema import (
    ExecutionResponse,
    SandboxConfigsResponse,
    TelemetryRequest,
    TelemetryResponse,
    WidgetCreateRequest,
    WidgetDetailResponse,
    WidgetExecuteInstalledRequest,
    WidgetExecuteRequest,
    WidgetInstalledResponse,
    WidgetLikeResponse,
    WidgetListResponse,
    WidgetOut,
    WidgetPageResponse,
    WidgetRatingRequest,
    WidgetRatingResponse,
    WidgetReportRequest,
    WidgetReportResponse,
    WidgetReviewPostRequest,
    WidgetReviewPostResponse,
    WidgetReviewRequest,
    WidgetReviewsResponse,
    WidgetSaveResponse,
    WidgetStatusResponse,
    WidgetStorageItemsResponse,
    WidgetStorageSetRequest,
    WidgetStorageStatusResponse,
    WidgetStorageValueResponse,
    WidgetSubmitRequest,
    WidgetTemplatesResponse,
    WidgetUpdateRequest,
)
from app.widgets.service import (
    create_widget,
    delete_widget,
    get_installed_widgets,
    get_widget,
    install_widget,
    list_my_widgets,
    list_reviews,
    list_widgets,
    post_review,
    rate_widget,
    report_widget,
    review_widget,
    set_like,
    set_save,
    submit_for_review,
    uninstall_widget,
    update_widget,
    viewer_state,
)
from app.widgets.size_reporter import SIZE_REPORTER_JS
from app.widgets.templates import BUILTIN_TEMPLATES

widget_router = APIRouter()


def _require_user(Authorize: AuthJWT, db: Session) -> User:
    """Extract and validate the authenticated user."""
    require_token(Authorize, db)
    user = get_user(Authorize.get_jwt_subject(), db)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    require_active(user)
    return user


# -- Public (optional auth) ------------------------------------------------


@widget_router.get("")
def browse_widgets(
    category: str | None = None,
    offset: int = 0,
    limit: int = 20,
    Authorize: AuthJWT = Depends(),
    db: Session = Depends(get_db),
) -> WidgetPageResponse:
    # /browse is public-read; a malformed token shouldn't block anon access.
    with contextlib.suppress(AuthJWTException):
        read_token(Authorize, db)
    widgets, has_more = list_widgets(
        db, status="approved", category=category, offset=offset, limit=limit
    )
    return WidgetPageResponse.model_validate({"widgets": widgets, "has_more": has_more})


# The SDK every rendered widget loads (radshift.storage, plus the height
# reporter that lets its frame fit the content). Read once at import.
WIDGET_SDK_JS = (FilePath(__file__).parent / "sdk.js").read_text() + SIZE_REPORTER_JS
SDK_CACHE_SECONDS = 300
WIDGET_SDK_TAG = '<script src="/widgets/sdk.js"></script>'
StorageKey = Path(pattern=WIDGET_STORAGE_KEY_PATTERN)


class JavaScriptResponse(Response):
    media_type = "application/javascript"


@widget_router.get("/sdk.js", response_class=JavaScriptResponse)
def widget_sdk() -> JavaScriptResponse:
    """The widget SDK; declared before /{widget_id} so the path isn't read as an id."""
    return JavaScriptResponse(
        WIDGET_SDK_JS, headers={"Cache-Control": f"public, max-age={SDK_CACHE_SECONDS}"}
    )


@widget_router.get(
    "/assets/freedoom/{name}",
    response_class=FileResponse,
    responses={200: {"content": {"application/octet-stream": {}}, "description": "The file"}},
)
def freedoom_asset(name: str) -> FileResponse:
    """Freedoom's engine, game data, source and licenses (freedoom_catalog.ASSETS), and nothing else.

    Public files under free licenses. Any origin may read them: the game runs
    in the store's sandbox, which has no origin of its own. Declared before
    /{widget_id} so the path isn't read as an id.
    """
    known = FREEDOOM_ASSETS.get(name)
    path = known[0] / name if known else None
    if known is None or path is None or not path.is_file():
        raise HTTPException(status_code=404, detail=ERROR_ASSET_NOT_FOUND)
    return FileResponse(
        path,
        media_type=known[1],
        headers={
            "Access-Control-Allow-Origin": "*",
            "Cache-Control": f"public, max-age={FREEDOOM_ASSET_CACHE_SECONDS}",
            "X-Content-Type-Options": "nosniff",
        },
    )


def render_csp() -> str:
    """Limits on a rendered widget, whatever its code does.

    frame-ancestors: only RadShift's own pages may embed it (no clickjacking
    from elsewhere). form-action 'none': no form posts a viewer's input to
    another site. base-uri 'none': no <base> redirecting its relative URLs.
    Network requests stay open: API-connector widgets need them.
    """
    ancestors = " ".join(Config.ALLOWED_ORIGINS)
    return f"frame-ancestors {ancestors}; form-action 'none'; base-uri 'none'"


def _framable() -> dict[str, str]:
    """Every widget page RadShift frames (render, sandbox, their not-found
    pages) carries its own policy, so the API's frame-ancestors 'none'
    (app/security/headers.py) never applies to it."""
    return {"Content-Security-Policy": render_csp()}


def with_sdk(html: str) -> str:
    """Load the SDK first thing in the widget's document, before its own scripts."""
    head = html.find("<head>")
    if head == -1:
        return WIDGET_SDK_TAG + html
    at = head + len("<head>")
    return html[:at] + WIDGET_SDK_TAG + html[at:]


@widget_router.get("/templates")
def list_templates() -> WidgetTemplatesResponse:
    return WidgetTemplatesResponse.model_validate({"templates": BUILTIN_TEMPLATES})


# -- Authenticated ----------------------------------------------------------


@widget_router.get("/my")
def my_widgets(Authorize: AuthJWT = Depends(), db: Session = Depends(get_db)) -> WidgetListResponse:
    user = _require_user(Authorize, db)
    return WidgetListResponse.model_validate({"widgets": list_my_widgets(user, db)})


@widget_router.get("/installed")
def installed_widgets(
    Authorize: AuthJWT = Depends(), db: Session = Depends(get_db)
) -> WidgetListResponse:
    user = _require_user(Authorize, db)
    return WidgetListResponse.model_validate({"widgets": get_installed_widgets(user, db)})


@widget_router.post("")
def create_widget_view(
    payload: WidgetCreateRequest,
    Authorize: AuthJWT = Depends(),
    db: Session = Depends(get_db),
) -> WidgetOut:
    user = _require_user(Authorize, db)
    return WidgetOut.model_validate(create_widget(user, payload.model_dump(), db))


@widget_router.post("/submit")
def submit_widget_view(
    payload: WidgetSubmitRequest,
    Authorize: AuthJWT = Depends(),
    db: Session = Depends(get_db),
) -> WidgetOut:
    user = _require_user(Authorize, db)
    return WidgetOut.model_validate(submit_for_review(user, payload.widget_id, db))


@widget_router.post("/{widget_id}/rate")
def rate_widget_view(
    widget_id: int,
    payload: WidgetRatingRequest,
    Authorize: AuthJWT = Depends(),
    db: Session = Depends(get_db),
) -> WidgetRatingResponse:
    user = _require_user(Authorize, db)
    return WidgetRatingResponse.model_validate(
        rate_widget(user, widget_id, payload.rating, None, db)
    )


@widget_router.post("/{widget_id}/like")
def like_widget_view(
    widget_id: int, Authorize: AuthJWT = Depends(), db: Session = Depends(get_db)
) -> WidgetLikeResponse:
    user = _require_user(Authorize, db)
    return WidgetLikeResponse.model_validate(set_like(user, widget_id, True, db))


@widget_router.delete("/{widget_id}/like")
def unlike_widget_view(
    widget_id: int, Authorize: AuthJWT = Depends(), db: Session = Depends(get_db)
) -> WidgetLikeResponse:
    user = _require_user(Authorize, db)
    return WidgetLikeResponse.model_validate(set_like(user, widget_id, False, db))


@widget_router.post("/{widget_id}/save")
def save_widget_view(
    widget_id: int, Authorize: AuthJWT = Depends(), db: Session = Depends(get_db)
) -> WidgetSaveResponse:
    user = _require_user(Authorize, db)
    return WidgetSaveResponse.model_validate(set_save(user, widget_id, True, db))


@widget_router.delete("/{widget_id}/save")
def unsave_widget_view(
    widget_id: int, Authorize: AuthJWT = Depends(), db: Session = Depends(get_db)
) -> WidgetSaveResponse:
    user = _require_user(Authorize, db)
    return WidgetSaveResponse.model_validate(set_save(user, widget_id, False, db))


@widget_router.get("/{widget_id}/reviews")
def list_reviews_view(widget_id: int, db: Session = Depends(get_db)) -> WidgetReviewsResponse:
    return WidgetReviewsResponse.model_validate({"reviews": list_reviews(widget_id, db)})


@widget_router.post("/{widget_id}/reviews")
def post_review_view(
    widget_id: int,
    payload: WidgetReviewPostRequest,
    Authorize: AuthJWT = Depends(),
    db: Session = Depends(get_db),
) -> WidgetReviewPostResponse:
    user = _require_user(Authorize, db)
    review = post_review(user, widget_id, payload.text, payload.rating, db)
    return WidgetReviewPostResponse.model_validate({"review": review})


@widget_router.post("/{widget_id}/report")
def report_widget_view(
    widget_id: int,
    payload: WidgetReportRequest,
    Authorize: AuthJWT = Depends(),
    db: Session = Depends(get_db),
) -> WidgetReportResponse:
    user = _require_user(Authorize, db)
    return WidgetReportResponse.model_validate(report_widget(user, widget_id, payload.reason, db))


@widget_router.post("/{widget_id}/install")
def install_widget_view(
    widget_id: int,
    Authorize: AuthJWT = Depends(),
    db: Session = Depends(get_db),
) -> WidgetInstalledResponse:
    user = _require_user(Authorize, db)
    return WidgetInstalledResponse.model_validate(install_widget(user, widget_id, db))


@widget_router.delete("/{widget_id}/install")
def uninstall_widget_view(
    widget_id: int,
    Authorize: AuthJWT = Depends(),
    db: Session = Depends(get_db),
) -> WidgetStatusResponse:
    user = _require_user(Authorize, db)
    return WidgetStatusResponse.model_validate(uninstall_widget(user, widget_id, db))


# -- Server-side execution --------------------------------------------------
#
# The executor is not a real sandbox (see app/widgets/executor.py), so running
# arbitrary code is off unless the operator opts in, and even then admin-only.
# Two switches, both must be on: the env var is the deploy-time ceiling, the
# widget-server-execution flag the runtime kill switch (off within seconds,
# no redeploy; app/flags/).

SERVER_EXECUTION_ENV_VAR = "WIDGET_SERVER_EXECUTION_ENABLED"


def _require_execution_allowed(Authorize: AuthJWT, db: Session) -> None:
    """401 unauthenticated, 503 when disabled, 403 for non-admins."""
    user = _require_user(Authorize, db)
    if os.getenv(SERVER_EXECUTION_ENV_VAR, "").lower() != "true" or not is_enabled(
        Flag.WIDGET_SERVER_EXECUTION, user
    ):
        raise HTTPException(
            status_code=503,
            detail="Server-side widget execution is disabled",
        )
    require_admin(user)


@widget_router.post("/execute", response_model_exclude_unset=True)
def execute_code(
    body: WidgetExecuteRequest,
    Authorize: AuthJWT = Depends(),
    db: Session = Depends(get_db),
) -> ExecutionResponse:
    """Execute code server-side for preview. Python and SQL only."""
    _require_execution_allowed(Authorize, db)
    if body.language == "python":
        return ExecutionResponse.model_validate(
            execute_python(body.code, input_data=body.input_data)
        )
    elif body.language == "sql":
        return ExecutionResponse.model_validate(execute_sql(body.code))
    raise HTTPException(status_code=400, detail="Unsupported language")


@widget_router.post("/{widget_id}/execute", response_model_exclude_unset=True)
def execute_widget(
    widget_id: int,
    body: WidgetExecuteInstalledRequest | None = None,
    Authorize: AuthJWT = Depends(),
    db: Session = Depends(get_db),
) -> ExecutionResponse:
    """Execute a widget's compute panel server-side. Returns stdout/stderr."""
    body = body or WidgetExecuteInstalledRequest()  # fresh per request, not a shared default
    _require_execution_allowed(Authorize, db)
    widget = get_widget(widget_id, db)
    if not widget:
        raise HTTPException(status_code=404, detail="Widget not found")
    compute_panel = widget.get("compute_panel")
    compute_language = widget.get("compute_language")
    if not compute_panel or not compute_language:
        raise HTTPException(status_code=400, detail="Widget has no compute panel")
    if widget.get("execution_mode") != "server":
        raise HTTPException(status_code=400, detail="Widget is not configured for server execution")
    if compute_language == "python":
        return ExecutionResponse.model_validate(
            execute_python(compute_panel, input_data=body.input_data)
        )
    if compute_language == "sql":
        return ExecutionResponse.model_validate(execute_sql(compute_panel))
    raise HTTPException(status_code=400, detail="Unsupported compute language")


# -- Admin only -------------------------------------------------------------


@widget_router.get("/pending")
def pending_widgets(
    Authorize: AuthJWT = Depends(), db: Session = Depends(get_db)
) -> WidgetPageResponse:
    user = _require_user(Authorize, db)
    require_admin(user)
    widgets, has_more = list_widgets(db, status="submitted")
    return WidgetPageResponse.model_validate({"widgets": widgets, "has_more": has_more})


@widget_router.post("/review")
def review_widget_view(
    payload: WidgetReviewRequest,
    Authorize: AuthJWT = Depends(),
    db: Session = Depends(get_db),
) -> WidgetOut:
    user = _require_user(Authorize, db)
    return WidgetOut.model_validate(
        review_widget(user, payload.widget_id, payload.action, payload.notes, db)
    )


# -- Sandbox / Quarantine ---------------------------------------------------


@widget_router.get("/sandbox/configs")
def get_sandbox_configs_endpoint() -> SandboxConfigsResponse:
    """List available browser/OS configurations for sandbox testing."""
    from app.widgets.sandbox import get_sandbox_configs

    return SandboxConfigsResponse.model_validate({"configs": get_sandbox_configs()})


@widget_router.get("/{widget_id}/sandbox", response_class=HTMLResponse)
def get_sandbox_render(
    widget_id: int,
    config_idx: Annotated[int, Query(ge=0, lt=len(BROWSER_OS_COMBOS))] = 0,
    time_limit: Annotated[int, Query(ge=0, le=MAX_SANDBOX_TIME_LIMIT_SECONDS)] = (
        SANDBOX_TIME_LIMIT_SECONDS
    ),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Render widget in quarantine mode with monitoring.

    ``time_limit`` is the run's kill switch in seconds; 0 runs it with no limit.
    """
    from app.widgets.sandbox import wrap_in_quarantine

    widget_data = get_widget(widget_id, db)
    if not widget_data:
        return HTMLResponse("<p>Widget not found</p>", status_code=404, headers=_framable())
    html = widget_data.get("html_output") or widget_data.get("code", "")
    kill_after_ms = time_limit * 1000 if time_limit else None
    user_agent = BROWSER_OS_COMBOS[config_idx]["user_agent"]
    quarantined = wrap_in_quarantine(html, widget_id, kill_after_ms, user_agent)
    return HTMLResponse(quarantined, headers=_framable())


@widget_router.post("/{widget_id}/sandbox/telemetry")
def submit_telemetry(
    widget_id: int,
    telemetry: TelemetryRequest,
    Authorize: AuthJWT = Depends(),
    db: Session = Depends(get_db),
) -> TelemetryResponse:
    """Submit captured telemetry from a sandbox session for analysis."""
    from app.widgets.sandbox import analyze_telemetry

    require_token(Authorize, db)
    analysis = analyze_telemetry(telemetry.events)
    return TelemetryResponse.model_validate({"analysis": analysis, "widget_id": widget_id})


# -- Parameterized routes (after fixed paths to avoid conflicts) ------------


@widget_router.get("/{widget_id}")
def get_widget_view(
    widget_id: int,
    viewer: User | None = Depends(optional_user),
    db: Session = Depends(get_db),
) -> WidgetDetailResponse:
    """Public read; with a login it also says what you've done with the widget."""
    widget = get_widget(widget_id, db)
    if not widget:
        raise HTTPException(status_code=404, detail="Widget not found")
    return WidgetDetailResponse.model_validate(
        {"widget": widget, **viewer_state(viewer, widget_id, db)}
    )


@widget_router.put("/{widget_id}")
def update_widget_view(
    widget_id: int,
    payload: WidgetUpdateRequest,
    Authorize: AuthJWT = Depends(),
    db: Session = Depends(get_db),
) -> WidgetOut:
    user = _require_user(Authorize, db)
    return WidgetOut.model_validate(
        update_widget(user, widget_id, payload.model_dump(exclude_unset=True), db)
    )


@widget_router.delete("/{widget_id}")
def delete_widget_view(
    widget_id: int,
    Authorize: AuthJWT = Depends(),
    db: Session = Depends(get_db),
) -> WidgetStatusResponse:
    user = _require_user(Authorize, db)
    return WidgetStatusResponse.model_validate(delete_widget(user, widget_id, db))


@widget_router.get("/{widget_id}/render", response_class=HTMLResponse)
def render_widget(widget_id: int, db: Session = Depends(get_db)) -> HTMLResponse:
    widget = get_widget(widget_id, db)
    if not widget or widget["status"] != "approved":
        return HTMLResponse("<p>Widget not available</p>", status_code=404, headers=_framable())
    # Use pre-compiled html_output when available; otherwise compile on the fly
    html = widget.get("html_output")
    if not html:
        # Try multi-panel compilation if panels are present
        if widget.get("html_panel") or widget.get("css_panel") or widget.get("compute_panel"):
            html = compile_multi_panel(
                html_panel=widget.get("html_panel", ""),
                css_panel=widget.get("css_panel", ""),
                js_code=widget.get("code", ""),
                compute_panel=widget.get("compute_panel"),
                compute_language=widget.get("compute_language"),
            )
        else:
            html = compile_to_html(
                widget.get("code", ""),
                widget.get("language", "html"),
                css=widget.get("css"),
            )
    return HTMLResponse(with_sdk(html), headers=_framable())


# -- Storage (radshift.storage in a widget; app/widgets/storage.py) ----------


@widget_router.get("/{widget_id}/storage")
def list_storage_view(
    widget_id: int, Authorize: AuthJWT = Depends(), db: Session = Depends(get_db)
) -> WidgetStorageItemsResponse:
    user = _require_user(Authorize, db)
    return WidgetStorageItemsResponse(items=storage.list_items(user, widget_id, db))


@widget_router.get("/{widget_id}/storage/{key}")
def get_storage_view(
    widget_id: int,
    key: str = StorageKey,
    Authorize: AuthJWT = Depends(),
    db: Session = Depends(get_db),
) -> WidgetStorageValueResponse:
    user = _require_user(Authorize, db)
    return WidgetStorageValueResponse(key=key, value=storage.get_item(user, widget_id, key, db))


@widget_router.put("/{widget_id}/storage/{key}")
def set_storage_view(
    widget_id: int,
    payload: WidgetStorageSetRequest,
    key: str = StorageKey,
    Authorize: AuthJWT = Depends(),
    db: Session = Depends(get_db),
) -> WidgetStorageStatusResponse:
    user = _require_user(Authorize, db)
    storage.set_item(user, widget_id, key, payload.value, db)
    return WidgetStorageStatusResponse(status="saved", key=key)


@widget_router.delete("/{widget_id}/storage/{key}")
def remove_storage_view(
    widget_id: int,
    key: str = StorageKey,
    Authorize: AuthJWT = Depends(),
    db: Session = Depends(get_db),
) -> WidgetStorageStatusResponse:
    user = _require_user(Authorize, db)
    storage.remove_item(user, widget_id, key, db)
    return WidgetStorageStatusResponse(status="removed", key=key)
