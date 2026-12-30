"""Application bootstrap and SQLAlchemy authentication integration tests."""

from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.authentication.auth_manager import AuthManager, AuthenticationError
from backend.database.models import Base
from backend.database.user_repository import (
    SQLAlchemyOTPRepository,
    SQLAlchemySessionRepository,
    SQLAlchemyUserRepository,
)
from backend.services.email_service import EmailService


class MockEmail:
    def __init__(self):
        self.messages = []

    def send_otp(self, email, otp, purpose):
        self.messages.append((email, otp, purpose))


@pytest.fixture
def db_auth():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    session = factory()
    email = MockEmail()
    auth = AuthManager(
        SQLAlchemyUserRepository(session),
        SQLAlchemyOTPRepository(session),
        SQLAlchemySessionRepository(session),
        email,
    )
    return auth, session, email


def test_sqlite_persistent_signup_verify_login(db_auth):
    auth, session, email = db_auth
    user_id = auth.signup("Test User", "test@example.com", "StrongPass1234", "StrongPass1234")
    otp = email.messages[-1][1]
    assert auth.verify_email(user_id, otp)
    session_id = auth.login("test@example.com", "StrongPass1234")
    assert auth.session_manager.get_active(session_id)


def test_sqlite_password_reset(db_auth):
    auth, _, email = db_auth
    user_id = auth.signup("Test User", "reset@example.com", "StrongPass1234", "StrongPass1234")
    auth.verify_email(user_id, email.messages[-1][1])
    auth.request_password_reset("reset@example.com")
    otp = email.messages[-1][1]
    assert auth.reset_password("reset@example.com", otp, "NewStrong12345", "NewStrong12345")


def test_sqlite_logout(db_auth):
    auth, _, email = db_auth
    user_id = auth.signup("Test User", "logout@example.com", "StrongPass1234", "StrongPass1234")
    auth.verify_email(user_id, email.messages[-1][1])
    session_id = auth.login("logout@example.com", "StrongPass1234")
    auth.session_manager.logout(session_id)
    assert auth.session_manager.get_active(session_id) is None


def test_resend_missing_configuration(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("RESEND_ENABLED", "true")
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.delenv("RESEND_FROM_EMAIL", raising=False)
    with pytest.raises(RuntimeError, match="not configured"):
        EmailService().send_otp("test@example.com", "123456", "verify")


def test_local_otp_is_printed_without_email(monkeypatch, capsys):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("RESEND_ENABLED", "false")
    EmailService().send_otp("local@example.com", "123456", "verify")
    assert "[local OTP] local@example.com: 123456 (verify)" in capsys.readouterr().out


@pytest.mark.parametrize("resend_enabled", ["false", "true"])
def test_production_never_prints_or_falls_back_to_local_otp(monkeypatch, capsys, resend_enabled):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("RESEND_ENABLED", resend_enabled)
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.delenv("RESEND_FROM_EMAIL", raising=False)

    with pytest.raises(RuntimeError):
        EmailService().send_otp("production@example.com", "123456", "verify")

    output = capsys.readouterr().out
    assert "[local OTP]" not in output
    assert "123456" not in output


def test_missing_environment_does_not_enable_local_otp(monkeypatch, capsys):
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.setenv("RESEND_ENABLED", "false")
    with pytest.raises(RuntimeError, match="APP_ENV"):
        EmailService().send_otp("unknown@example.com", "123456", "verify")
    assert "[local OTP]" not in capsys.readouterr().out


@patch("backend.services.email_service.httpx.post")
def test_resend_failure_is_safe(post, monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("RESEND_ENABLED", "true")
    monkeypatch.setenv("RESEND_API_KEY", "test-key")
    monkeypatch.setenv("RESEND_FROM_EMAIL", "test@example.com")
    post.side_effect = RuntimeError("network failure")
    with pytest.raises(Exception):
        EmailService().send_otp("recipient@example.com", "123456", "verify")


def test_login_failure_generic(db_auth):
    auth, _, _ = db_auth
    with pytest.raises(AuthenticationError, match="Invalid email or password"):
        auth.login("missing@example.com", "StrongPass1234")
