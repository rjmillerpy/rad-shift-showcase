"""Tests for app/common/email.py — Resend, the local mailbox, and the console fallback."""

from unittest.mock import MagicMock, patch

import httpx
import pytest


class TestExpiryPhrase:
    def test_derives_from_auth_constants(self):
        """The '24 hours' phrase must trace back to the auth constants (rule 16)."""
        from app.auth.constants import VERIFICATION_TOKEN_EXPIRY_SECONDS
        from app.common.email import _expiry_phrase

        expected_hours = VERIFICATION_TOKEN_EXPIRY_SECONDS // 3600
        assert f"{expected_hours} hours" in _expiry_phrase()


class TestSendVerificationEmail:
    def test_console_mode_returns_true_without_api_key(self, monkeypatch):
        monkeypatch.setattr("app.common.email.RESEND_API_KEY", None)
        monkeypatch.setattr("app.common.email.SMTP_HOST", None)
        from app.common.email import send_verification_email

        assert send_verification_email("user@example.com", "abc123") is True

    def test_resend_success(self, monkeypatch):
        monkeypatch.setattr("app.common.email.RESEND_API_KEY", "re_test_key")
        mock_response = MagicMock()
        mock_response.status_code = 200
        with patch("httpx.post", return_value=mock_response) as mock_post:
            from app.common.email import send_verification_email

            assert send_verification_email("user@example.com", "token123") is True
            mock_post.assert_called_once()

    def test_resend_uses_configured_timeout(self, monkeypatch):
        monkeypatch.setattr("app.common.email.RESEND_API_KEY", "re_test_key")
        from app.common.constants import EMAIL_TIMEOUT_SECONDS

        mock_response = MagicMock(status_code=200)
        with patch("httpx.post", return_value=mock_response) as mock_post:
            from app.common.email import send_verification_email

            send_verification_email("user@example.com", "token123")
            call_kwargs = mock_post.call_args.kwargs
            assert call_kwargs["timeout"] == EMAIL_TIMEOUT_SECONDS

    def test_resend_api_error_returns_false(self, monkeypatch):
        monkeypatch.setattr("app.common.email.RESEND_API_KEY", "re_test_key")
        mock_response = MagicMock()
        mock_response.status_code = 500
        mock_response.text = "Internal Server Error"
        with patch("httpx.post", return_value=mock_response):
            from app.common.email import send_verification_email

            assert send_verification_email("user@example.com", "token123") is False

    def test_resend_timeout_returns_false(self, monkeypatch):
        monkeypatch.setattr("app.common.email.RESEND_API_KEY", "re_test_key")
        with patch("httpx.post", side_effect=httpx.TimeoutException("timeout")):
            from app.common.email import send_verification_email

            assert send_verification_email("user@example.com", "token123") is False

    def test_resend_generic_exception_returns_false(self, monkeypatch):
        monkeypatch.setattr("app.common.email.RESEND_API_KEY", "re_test_key")
        with patch("httpx.post", side_effect=ConnectionError("network down")):
            from app.common.email import send_verification_email

            assert send_verification_email("user@example.com", "token123") is False

    @pytest.mark.parametrize(
        "to_email,token",
        [
            ("alice@example.com", "tok1"),
            ("bob@test.org", "tok2"),
            ("x@y.z", "short"),
        ],
        ids=["alice", "bob", "single_char_local"],
    )
    def test_console_mode_various_inputs(self, monkeypatch, to_email, token):
        monkeypatch.setattr("app.common.email.RESEND_API_KEY", None)
        monkeypatch.setattr("app.common.email.SMTP_HOST", None)
        from app.common.email import send_verification_email

        assert send_verification_email(to_email, token) is True


class TestLocalMailbox:
    @pytest.fixture
    def smtp(self, monkeypatch):
        monkeypatch.setattr("app.common.email.RESEND_API_KEY", None)
        monkeypatch.setattr("app.common.email.SMTP_HOST", "mailpit")
        with patch("smtplib.SMTP") as smtp:
            yield smtp

    def test_sends_text_and_html_with_the_link(self, smtp):
        from app.common.email import send_password_reset_email

        assert send_password_reset_email("user@example.com", "ann", "tok-1") is True
        message = smtp.return_value.__enter__.return_value.send_message.call_args.args[0]
        assert message["To"] == "user@example.com"
        for kind in ("plain", "html"):
            body = message.get_body(preferencelist=(kind,)).get_content()
            assert "/reset-password?token=tok-1" in body

    def test_a_username_cannot_add_markup(self, smtp):
        from app.common.email import send_password_reset_email

        send_password_reset_email("user@example.com", '<a href="http://evil">x</a>', "tok")
        message = smtp.return_value.__enter__.return_value.send_message.call_args.args[0]
        assert '<a href="http://evil' not in message.get_body(("html",)).get_content()

    def test_an_unreachable_mailbox_returns_false(self, smtp):
        from app.common.email import send_verification_email

        smtp.side_effect = ConnectionRefusedError
        assert send_verification_email("user@example.com", "tok") is False

    def test_resend_wins_when_both_are_set(self, smtp, monkeypatch):
        from app.common.email import send_verification_email

        monkeypatch.setattr("app.common.email.RESEND_API_KEY", "re_test_key")
        with patch("httpx.post", return_value=MagicMock(status_code=200)) as post:
            assert send_verification_email("user@example.com", "tok") is True
        post.assert_called_once()
        smtp.assert_not_called()
