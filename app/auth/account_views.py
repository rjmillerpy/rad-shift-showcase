"""Account endpoints: staying signed in, signing out, passwords, email address,
deleting the account and taking a copy of its data."""

from fastapi import APIRouter, BackgroundTasks, Cookie, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.account import deletion
from app.account.export import export_zip
from app.auth import recovery, sessions, two_step
from app.auth.constants import SESSION_COOKIE, SESSION_COOKIE_PATH, SESSION_MAX_SECONDS
from app.auth.models import User
from app.auth.schema import (
    AccountResponse,
    BackupCodes,
    ChangeEmailRequest,
    ChangePasswordRequest,
    ConfirmEmailRequest,
    DeletionScheduled,
    ForgotPasswordRequest,
    LoginResponse,
    PasswordCheck,
    ResetPasswordRequest,
    SessionListResponse,
    SessionResponse,
    TwoStepChangeRequest,
    TwoStepCodeRequest,
    TwoStepSetup,
    TwoStepStatus,
)
from app.common import email as mail
from app.common.auth_jwt import AuthJWT
from app.common.config import Config
from app.common.db import get_db
from app.common.schema import MessageResponse
from app.common.utils import get_user

account_router = APIRouter()


class ZipResponse(Response):
    media_type = "application/zip"


RESET_SENT = "If an account uses that address, we've sent it a link. It works for one hour."


def set_session_cookie(response: Response, secret: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        secret,
        max_age=SESSION_MAX_SECONDS,
        path=SESSION_COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=mail.APP_URL.startswith("https://"),
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(
        SESSION_COOKIE,
        path=SESSION_COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=mail.APP_URL.startswith("https://"),
    )


def own_site_only(request: Request) -> None:
    """Refuse requests another site's page sends with our cookie.

    These take no body, so the browser sends them without asking first (no
    CORS preflight). Browsers always name the page's origin on a POST.
    """
    origin = request.headers.get("origin")
    if origin is not None and origin not in Config.ALLOWED_ORIGINS:
        raise HTTPException(status_code=403, detail="Not allowed from this site")


def account_user(Authorize: AuthJWT = Depends(), db: Session = Depends(get_db)) -> User:
    """Whoever is signed in, suspended people included: it's still their account."""
    sessions.require_token(Authorize, db)
    user = get_user(Authorize.get_jwt_subject(), db)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user


def _refused(err: recovery.AccountError) -> HTTPException:
    return HTTPException(status_code=400, detail=str(err))


# ── Sign-ins ──────────────────────────────────────────────────────────────


@account_router.post("/refresh", dependencies=[Depends(own_site_only)])
def refresh(
    Authorize: AuthJWT = Depends(),
    rs_session: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> LoginResponse:
    """Trade the session cookie for a new access token."""
    renewed = sessions.renew(rs_session, db)
    if renewed is None:
        raise HTTPException(status_code=401, detail=sessions.SESSION_ENDED_MESSAGE)
    user, session = renewed
    token = Authorize.create_access_token(subject=str(user.username), session_id=session.id)
    return LoginResponse(access_token=token, email_verified=user.email_verified)


@account_router.post("/logout", dependencies=[Depends(own_site_only)])
def logout(
    response: Response,
    rs_session: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> MessageResponse:
    sessions.end_session_of(rs_session, db)
    clear_session_cookie(response)
    return MessageResponse(message="Signed out")


@account_router.post("/logout-everywhere")
def logout_everywhere(
    response: Response, user: User = Depends(account_user), db: Session = Depends(get_db)
) -> MessageResponse:
    sessions.end_all_sessions(user, db)
    db.commit()
    clear_session_cookie(response)
    return MessageResponse(message="Signed out everywhere")


@account_router.get("/sessions")
def list_sessions(
    Authorize: AuthJWT = Depends(),
    user: User = Depends(account_user),
    db: Session = Depends(get_db),
) -> SessionListResponse:
    current = Authorize.get_session_id()
    rows = [
        SessionResponse(
            id=row.id,
            device=row.device,
            created_at=row.created_at,
            last_used_at=row.last_used_at,
            current=row.id == current,
        )
        for row in sessions.live_sessions(user, db)
    ]
    return SessionListResponse(sessions=rows)


@account_router.delete("/sessions/{session_id}")
def end_session(
    session_id: int, user: User = Depends(account_user), db: Session = Depends(get_db)
) -> MessageResponse:
    if not sessions.end_session(session_id, user, db):
        raise HTTPException(status_code=404, detail="That device is already signed out")
    return MessageResponse(message="Signed out")


# ── Account details ───────────────────────────────────────────────────────


@account_router.get("/account")
def account(user: User = Depends(account_user)) -> AccountResponse:
    return AccountResponse(
        username=user.username, email=user.email, email_verified=bool(user.email_verified)
    )


@account_router.post("/forgot-password")
def forgot_password(
    body: ForgotPasswordRequest, later: BackgroundTasks, db: Session = Depends(get_db)
) -> MessageResponse:
    """The same answer either way, so nobody can find out who has an account.

    The emails go out after the answer: waiting for them would give it away.
    """
    for address, username, secret in recovery.start_password_reset(body.email, db):
        later.add_task(mail.send_password_reset_email, address, username, secret)
    return MessageResponse(message=RESET_SENT)


@account_router.post("/reset-password")
def reset_password(
    body: ResetPasswordRequest, later: BackgroundTasks, db: Session = Depends(get_db)
) -> MessageResponse:
    try:
        user = recovery.finish_password_reset(body.token, body.password, db)
    except recovery.AccountError as err:
        raise _refused(err) from err
    if user.email:
        later.add_task(mail.send_password_changed_email, str(user.email), str(user.username))
    return MessageResponse(message="Your password is changed. Please log in with the new one.")


@account_router.put("/password")
def change_password(
    body: ChangePasswordRequest,
    later: BackgroundTasks,
    Authorize: AuthJWT = Depends(),
    user: User = Depends(account_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    keep = Authorize.get_session_id()
    try:
        recovery.change_password(user, body.current_password, body.new_password, keep, db)
    except recovery.AccountError as err:
        raise _refused(err) from err
    if user.email:
        later.add_task(mail.send_password_changed_email, str(user.email), str(user.username))
    return MessageResponse(message="Password changed. Your other devices are signed out.")


@account_router.post("/email")
def change_email(
    body: ChangeEmailRequest, user: User = Depends(account_user), db: Session = Depends(get_db)
) -> MessageResponse:
    address = body.email.strip()
    try:
        secret = recovery.start_email_change(user, address, body.password, db)
    except recovery.AccountError as err:
        raise _refused(err) from err
    if not mail.send_email_change_email(address, str(user.username), secret):
        raise HTTPException(status_code=503, detail="We couldn't send the email. Please try again.")
    return MessageResponse(message=f"We've sent a link to {address}. Open it to finish the change.")


@account_router.post("/email/confirm")
def confirm_email(
    body: ConfirmEmailRequest, later: BackgroundTasks, db: Session = Depends(get_db)
) -> MessageResponse:
    """Works without signing in: the link may be opened on another device."""
    try:
        user, previous = recovery.finish_email_change(body.token, db)
    except recovery.AccountError as err:
        raise _refused(err) from err
    if previous:
        later.add_task(mail.send_email_changed_email, previous, str(user.username))
    return MessageResponse(message="Your email address is changed.")


# ── Two-step sign-in ──────────────────────────────────────────────────────


def _two_step_refused(err: recovery.AccountError) -> HTTPException:
    return HTTPException(status_code=429 if str(err) == two_step.TOO_MANY else 400, detail=str(err))


@account_router.get("/two-step")
def two_step_status(
    user: User = Depends(account_user), db: Session = Depends(get_db)
) -> TwoStepStatus:
    return TwoStepStatus(
        on=two_step.is_on(user),
        backup_codes_left=two_step.backup_codes_left(user, db),
        required=bool(user.is_admin),
    )


@account_router.post("/two-step/start")
def two_step_start(
    body: PasswordCheck, user: User = Depends(account_user), db: Session = Depends(get_db)
) -> TwoStepSetup:
    """A new key for the authenticator app. Nothing changes until a code confirms it."""
    try:
        link = two_step.start(user, body.password, db)
    except recovery.AccountError as err:
        raise _two_step_refused(err) from err
    key = link.split("secret=", 1)[1].split("&", 1)[0]
    return TwoStepSetup(setup_link=link, key=key)


@account_router.post("/two-step/confirm")
def two_step_confirm(
    body: TwoStepCodeRequest,
    Authorize: AuthJWT = Depends(),
    user: User = Depends(account_user),
    db: Session = Depends(get_db),
) -> BackupCodes:
    """Turn it on with the app's first code. Signs out every other device."""
    try:
        codes = two_step.confirm(user, body.code, Authorize.get_session_id(), db)
    except recovery.AccountError as err:
        raise _two_step_refused(err) from err
    return BackupCodes(codes=codes)


@account_router.post("/two-step/backup-codes")
def two_step_backup_codes(
    body: TwoStepChangeRequest, user: User = Depends(account_user), db: Session = Depends(get_db)
) -> BackupCodes:
    """Ten new backup codes; the old ones stop working."""
    try:
        codes = two_step.replace_backup_codes(user, body.password, body.code, db)
    except recovery.AccountError as err:
        raise _two_step_refused(err) from err
    return BackupCodes(codes=codes)


@account_router.post("/two-step/off")
def two_step_off(
    body: TwoStepChangeRequest, user: User = Depends(account_user), db: Session = Depends(get_db)
) -> MessageResponse:
    try:
        two_step.turn_off(user, body.password, body.code, db)
    except recovery.AccountError as err:
        raise _two_step_refused(err) from err
    message = "Two-step sign-in is off."
    if user.is_admin:
        message += " Admin tools need it, so they're closed until you turn it on again."
    return MessageResponse(message=message)


# ── Leaving ───────────────────────────────────────────────────────────────


@account_router.post(
    "/export",
    dependencies=[Depends(own_site_only)],
    response_class=ZipResponse,
    responses={200: {"content": {"application/zip": {}}, "description": "Your data, zipped"}},
)
def export_data(
    body: PasswordCheck, user: User = Depends(account_user), db: Session = Depends(get_db)
) -> ZipResponse:
    """A zip of everything this account has, for the person to keep."""
    if not user.check_password(body.password):
        raise HTTPException(status_code=400, detail="That password isn't right.")
    name = f"radshift-data-{user.username}.zip"
    return ZipResponse(
        export_zip(user, db),
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@account_router.post("/delete-account", dependencies=[Depends(own_site_only)])
def delete_account(
    body: PasswordCheck,
    response: Response,
    user: User = Depends(account_user),
    db: Session = Depends(get_db),
) -> DeletionScheduled:
    """Sign out everywhere and erase the account in 30 days, unless they sign in again."""
    try:
        erase_at = deletion.request_deletion(user, body.password, db)
    except recovery.AccountError as err:
        raise _refused(err) from err
    clear_session_cookie(response)
    return DeletionScheduled(
        message="Your account will be deleted in 30 days. Sign in before then to keep it.",
        erase_at=erase_at,
    )
