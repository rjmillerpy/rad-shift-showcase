"""Email delivery: Resend when RESEND_API_KEY is set, else the SMTP server in
SMTP_HOST (the local stack's Mailpit, a mailbox that sends nothing on), else
the log."""

import logging
import os
import smtplib
from email.message import EmailMessage
from html import escape

import httpx

from app.auth.constants import (
    EMAIL_CHANGE_EXPIRY_SECONDS,
    PASSWORD_RESET_EXPIRY_SECONDS,
    VERIFICATION_TOKEN_EXPIRY_SECONDS,
)
from app.common.constants import DEFAULT_FROM_EMAIL, EMAIL_TIMEOUT_SECONDS

logger = logging.getLogger(__name__)

RESEND_API_KEY = os.getenv("RESEND_API_KEY")
FROM_EMAIL = os.getenv("FROM_EMAIL", DEFAULT_FROM_EMAIL)
SMTP_HOST = os.getenv("SMTP_HOST")
SMTP_PORT = int(os.getenv("SMTP_PORT", "1025"))
APP_URL = os.getenv("APP_URL", "http://localhost:3000")


def _expiry_phrase(seconds: int = VERIFICATION_TOKEN_EXPIRY_SECONDS) -> str:
    hours = seconds // 3600
    return f"This link expires in {hours} hour{'' if hours == 1 else 's'}."


def send_verification_email(to_email: str, token: str) -> bool:
    """Send a verification email. Returns True on success (or console fallback)."""
    return _send(
        to_email,
        subject="Verify your rad-shift account",
        heading="Welcome to rad-shift!",
        lines=["Click the link below to verify your email address:"],
        link=f"{APP_URL}/verify?token={token}",
        after=[_expiry_phrase()],
    )


def send_password_reset_email(to_email: str, username: str, token: str) -> bool:
    return _send(
        to_email,
        subject="Reset your rad-shift password",
        heading="Reset your password",
        lines=[f"Someone asked to reset the password for {username}. To choose a new one:"],
        link=f"{APP_URL}/reset-password?token={token}",
        after=[
            _expiry_phrase(PASSWORD_RESET_EXPIRY_SECONDS),
            "If it wasn't you, ignore this email. Your password hasn't changed.",
        ],
    )


def send_password_changed_email(to_email: str, username: str) -> bool:
    return _send(
        to_email,
        subject="Your rad-shift password was changed",
        heading="Your password was changed",
        lines=[
            f"The password for {username} was just changed, and other devices were signed out.",
            "If it wasn't you, reset your password now:",
        ],
        link=f"{APP_URL}/forgot-password",
    )


def send_email_change_email(to_email: str, username: str, token: str) -> bool:
    return _send(
        to_email,
        subject="Confirm your new email address",
        heading="Confirm your new email address",
        lines=[f"To use this address for the rad-shift account {username}:"],
        link=f"{APP_URL}/confirm-email?token={token}",
        after=[
            _expiry_phrase(EMAIL_CHANGE_EXPIRY_SECONDS),
            "If you didn't ask for this, ignore this email.",
        ],
    )


def send_email_changed_email(to_email: str, username: str) -> bool:
    """To the old address, which can no longer be used to get back in."""
    return _send(
        to_email,
        subject="Your rad-shift email address was changed",
        heading="Your email address was changed",
        lines=[
            f"The account {username} now uses a different email address.",
            "If it wasn't you, log in, change your password and set the address back:",
        ],
        link=f"{APP_URL}/settings/account",
    )


def _send(
    to_email: str,
    *,
    subject: str,
    heading: str,
    lines: list[str],
    link: str,
    after: list[str] | None = None,
) -> bool:
    if not RESEND_API_KEY and not SMTP_HOST:
        return _send_via_console(to_email, subject, link)
    after = after or []
    url = escape(link)
    paragraphs = [
        *map(escape, lines),
        f'<a href="{url}">{url}</a>',
        *map(escape, after),
    ]
    html = f"<h2>{escape(heading)}</h2>" + "".join(f"<p>{text}</p>" for text in paragraphs)
    if RESEND_API_KEY:
        return _send_via_resend(to_email, subject, html)
    return _send_via_smtp(to_email, subject, "\n\n".join([heading, *lines, link, *after]), html)


def _send_via_resend(to_email: str, subject: str, html: str) -> bool:
    """Call the Resend API. Broad `Exception` catch is intentional: email is
    best-effort — any transport/API failure degrades to False and is logged."""
    try:
        response = httpx.post(
            "https://api.resend.com/emails",
            headers={
                "Authorization": f"Bearer {RESEND_API_KEY}",
                "Content-Type": "application/json",
            },
            json={"from": FROM_EMAIL, "to": [to_email], "subject": subject, "html": html},
            timeout=EMAIL_TIMEOUT_SECONDS,
        )
    except Exception as exc:  # noqa: BLE001 — see docstring above
        logger.error("Failed to send email via Resend: %s", exc)
        return False

    if response.status_code == 200:
        logger.info("Email sent to %s via Resend: %s", to_email, subject)
        return True
    logger.error("Resend API error: %s %s", response.status_code, response.text)
    return False


def _send_via_smtp(to_email: str, subject: str, text: str, html: str) -> bool:
    """Plain SMTP without a login, for a mail catcher on the same network.
    Best-effort like Resend: any failure degrades to False and is logged."""
    try:
        message = EmailMessage()
        message["From"] = FROM_EMAIL
        message["To"] = to_email
        message["Subject"] = subject
        message.set_content(text)
        message.add_alternative(html, subtype="html")
        with smtplib.SMTP(SMTP_HOST or "", SMTP_PORT, timeout=EMAIL_TIMEOUT_SECONDS) as server:
            server.send_message(message)
    except Exception as exc:  # noqa: BLE001 — see docstring above
        logger.error("Failed to send email via SMTP: %s", exc)
        return False
    logger.info("Email sent via SMTP: %s", subject)
    return True


def _send_via_console(to_email: str, subject: str, link: str) -> bool:
    logger.info("=" * 60)
    logger.info("EMAIL (console mode): %s", subject)
    logger.info("To: %s", to_email)
    logger.info("Link: %s", link)
    logger.info("=" * 60)
    return True
