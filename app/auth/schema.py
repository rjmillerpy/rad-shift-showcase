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
    # Empty when two-step sign-in is on: send second_step_pass and a code to
    # /auth/login/code for the token (app/auth/two_step.py).
    access_token: str
    email_verified: bool
    second_step_pass: str | None = None
    # Signing in stopped this account's deletion (app/account/deletion.py).
    deletion_cancelled: bool = False


class SecondStepRequest(BaseModel):
    second_step_pass: str = Field(min_length=1, max_length=2000)
    code: str = Field(min_length=1, max_length=40)


class TwoStepCodeRequest(BaseModel):
    code: str = Field(min_length=1, max_length=40)


class TwoStepChangeRequest(BaseModel):
    """Changing two-step sign-in takes the password and a code."""

    password: str = Field(min_length=1, max_length=200)
    code: str = Field(min_length=1, max_length=40)


class TwoStepStatus(FrozenModel):
    on: bool
    backup_codes_left: int
    # Admin tools need it on (User.can_admin).
    required: bool


class TwoStepSetup(FrozenModel):
    """Shown once while setting up: the QR code's link, and the key to type by hand."""

    setup_link: str
    key: str


class BackupCodes(FrozenModel):
    """Shown once. Each works one time."""

    codes: list[str]


class PasswordCheck(BaseModel):
    """Saying it's really you before something you can't take back."""

    password: str = Field(..., min_length=1, max_length=200)


class DeletionScheduled(FrozenModel):
    message: str
    erase_at: int
