"""Pydantic request and response schemas for auth endpoints."""

from datetime import date

from pydantic import BaseModel, Field

from app.common.schema import FrozenModel


class AuthData(BaseModel):
    username: str
    password: str
    email: str | None = None


class SignupData(AuthData):
    """Signing up also asks for a birthdate (13+; 18+ for anything with strangers)."""

    birthdate: date | None = None


class PromoteAdminRequest(BaseModel):
    secret: str = Field(..., min_length=1)


class ForgotPasswordRequest(BaseModel):
    email: str = Field(..., min_length=1, max_length=255)


class ResetPasswordRequest(BaseModel):
    token: str = Field(..., min_length=1, max_length=200)
    password: str


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


class ChangeEmailRequest(BaseModel):
    email: str = Field(..., min_length=1, max_length=255)
    password: str


class ConfirmEmailRequest(BaseModel):
    token: str = Field(..., min_length=1, max_length=200)


class AccountResponse(FrozenModel):
    username: str
    email: str | None
    email_verified: bool


class SessionResponse(FrozenModel):
    """One sign-in. Times are Unix seconds."""

    id: int
    device: str
    created_at: int
    last_used_at: int
    current: bool


class SessionListResponse(FrozenModel):
    sessions: list[SessionResponse]


class LoginResponse(FrozenModel):
    access_token: str
    email_verified: bool
    # Signing in stopped this account's deletion (app/account/deletion.py).
    deletion_cancelled: bool = False


class PasswordCheck(BaseModel):
    """Saying it's really you before something you can't take back."""

    password: str = Field(..., min_length=1, max_length=200)


class DeletionScheduled(FrozenModel):
    message: str
    erase_at: int
