"""Auth API endpoints — signup, login, verify, resend, promote-admin."""

from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Request, Response
from sqlalchemy.orm import Session

from app.account.deletion import cancel_deletion
from app.auth import two_step
from app.auth.account_views import account_router, set_session_cookie
from app.auth.models import User
from app.auth.recovery import AccountError
from app.auth.schema import (
    AuthData,
    LoginResponse,
    PromoteAdminRequest,
    SecondStepRequest,
    SignupData,
)
from app.auth.service import (
    PromotionResult,
    authenticate_user,
    promote_to_admin,
    register_user,
    resend_verification,
    verify_email,
)
from app.auth.sessions import end_session_of, require_token, start_session
from app.common.auth_jwt import AuthJWT
from app.common.db import get_db
from app.common.schema import MessageResponse

auth_router = APIRouter()
auth_router.include_router(account_router)

_PROMOTION_ERRORS: dict[PromotionResult, tuple[int, str]] = {
    PromotionResult.NOT_CONFIGURED: (503, "Admin promotion not configured"),
    PromotionResult.WRONG_SECRET: (403, "Invalid admin secret"),
    PromotionResult.USER_NOT_FOUND: (404, "User not found"),
    PromotionResult.CLOSED: (
        403,
        "There's an admin already: the admin secret only makes the first one",
    ),
}


@auth_router.post("/signup")
def signup(data: SignupData, db: Session = Depends(get_db)) -> MessageResponse:
    success, msg = register_user(data, db)
    if not success:
        raise HTTPException(status_code=400, detail=msg)
    return MessageResponse(
        message="User created successfully. Please check your email to verify your account."
    )


@auth_router.post("/login")
def login(
    data: AuthData,
    request: Request,
    response: Response,
    Authorize: AuthJWT = Depends(),
    rs_session: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> LoginResponse:
    user = authenticate_user(data, db)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    if two_step.is_on(user):
        # No session yet: the password only earns the chance to give a code.
        return LoginResponse(
            access_token="",  # nosec B106 - no token yet: the code step comes first
            email_verified=user.email_verified,
            second_step_pass=two_step.issue_pass(user),
        )
    return _sign_in(user, request, response, Authorize, rs_session, db)


@auth_router.post("/login/code")
def login_code(
    body: SecondStepRequest,
    request: Request,
    response: Response,
    Authorize: AuthJWT = Depends(),
    rs_session: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> LoginResponse:
    """The second step: the pass from /auth/login and a code from the app, or a backup code."""
    try:
        user = two_step.user_for_pass(body.second_step_pass, db)
        if not two_step.verify(user, body.code, db):
            raise AccountError(two_step.WRONG_CODE)
    except AccountError as err:
        status = 429 if str(err) == two_step.TOO_MANY else 400
        raise HTTPException(status_code=status, detail=str(err)) from err
    return _sign_in(user, request, response, Authorize, rs_session, db)


def _sign_in(
    user: User,
    request: Request,
    response: Response,
    Authorize: AuthJWT,
    rs_session: str | None,
    db: Session,
) -> LoginResponse:
    end_session_of(rs_session, db)  # this browser's last sign-in, replaced by the new one
    session, secret = start_session(user, request.headers.get("user-agent"), db)
    set_session_cookie(response, secret)
    cancelled = cancel_deletion(user, db)
    token = Authorize.create_access_token(subject=user.username, session_id=session.id)
    return LoginResponse(
        access_token=token, email_verified=user.email_verified, deletion_cancelled=cancelled
    )


@auth_router.get("/verify")
def verify(token: str = Query(..., min_length=1), db: Session = Depends(get_db)) -> MessageResponse:
    success, msg = verify_email(token, db)
    if not success:
        raise HTTPException(status_code=400, detail=msg)
    return MessageResponse(message=msg)


@auth_router.post("/resend-verification")
def resend(Authorize: AuthJWT = Depends(), db: Session = Depends(get_db)) -> MessageResponse:
    require_token(Authorize, db)
    username = Authorize.get_jwt_subject()
    success, msg = resend_verification(username, db)
    if not success:
        raise HTTPException(status_code=400, detail=msg)
    return MessageResponse(message=msg)


@auth_router.get("/protected")
def protected(Authorize: AuthJWT = Depends(), db: Session = Depends(get_db)) -> MessageResponse:
    require_token(Authorize, db)
    current_user = Authorize.get_jwt_subject()
    return MessageResponse(message=f"Hello {current_user}, you are authorized!")


@auth_router.post("/promote-admin")
def promote_admin(
    body: PromoteAdminRequest,
    Authorize: AuthJWT = Depends(),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Promote the current user to admin. Requires ADMIN_SECRET in request body."""
    require_token(Authorize, db)
    username = Authorize.get_jwt_subject()
    result = promote_to_admin(username, body.secret, db)
    if result is not PromotionResult.PROMOTED:
        status, detail = _PROMOTION_ERRORS[result]
        raise HTTPException(status_code=status, detail=detail)
    return MessageResponse(message=f"{username} is now an admin")
