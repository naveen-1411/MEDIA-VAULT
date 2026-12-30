"""Focused Phase 9 configuration and database/session reliability tests."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

import backend.database.connection as connection_module
from backend.authentication.auth_manager import AuthManager
from backend.database.user_repository import (
    AuthenticationTransactionConflict,
    SQLAlchemyOTPRepository,
    SQLAlchemySessionRepository,
    SQLAlchemyUserRepository,
)
from backend.database.connection import close_session, commit_or_rollback, create_database_engine
from backend.database.models import Base, OTPVerification, User
from backend.security.configuration import ConfigurationError, validate_environment


def production_environment(**overrides):
    values = {
        "APP_ENV": "production",
        "DATABASE_URL": "postgresql+psycopg://user:password@localhost/database",
        "APP_SECRET_KEY": "G7v!2Qp9xL4mN8sR1cT6yH3zK5wE0uA7",
        "RATE_LIMIT_HASH_KEY": "4xM!9qP2vL7kS8nR5tY3cH6jW1bD0eU",
        "R2_ENABLED": "false",
        "R2_ENDPOINT_URL": "https://example.r2.cloudflarestorage.com",
        "R2_ACCESS_KEY_ID": "access-key",
        "R2_SECRET_ACCESS_KEY": "secret-key",
        "R2_BUCKET_NAME": "private-bucket",
        "RESEND_ENABLED": "false",
        "RESEND_API_KEY": "resend-key",
        "RESEND_FROM_EMAIL": "noreply@example.com",
        "ADMIN_EMAILS": "admin@example.com",
    }
    values.update(overrides)
    return values


def test_development_environment_does_not_require_production_secrets():
    assert validate_environment({"APP_ENV": "development"}) == {"APP_ENV": "development"}


def test_production_environment_requires_all_settings():
    values = production_environment()
    values.pop("DATABASE_URL")
    with pytest.raises(ConfigurationError, match="DATABASE_URL"):
        validate_environment(values)


def test_production_requires_rate_limit_hash_key():
    values = production_environment()
    values.pop("RATE_LIMIT_HASH_KEY")
    with pytest.raises(ConfigurationError, match="RATE_LIMIT_HASH_KEY"):
        validate_environment(values)


def test_production_requires_explicit_feature_configuration():
    values = production_environment()
    values.pop("R2_ENABLED")
    with pytest.raises(ConfigurationError, match="R2_ENABLED"):
        validate_environment(values)


def test_enabled_r2_requires_complete_configuration():
    values = production_environment(R2_ENABLED="true", R2_ENDPOINT_URL="")
    with pytest.raises(ConfigurationError, match="R2_ENDPOINT_URL"):
        validate_environment(values)


def test_enabled_resend_requires_complete_configuration():
    values = production_environment(RESEND_ENABLED="true", RESEND_API_KEY="")
    with pytest.raises(ConfigurationError, match="RESEND_API_KEY"):
        validate_environment(values)


@pytest.mark.parametrize("secret", ["short", "A" * 40, "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"])
def test_production_rejects_weak_app_secret(secret):
    with pytest.raises(ConfigurationError, match="APP_SECRET_KEY"):
        validate_environment(production_environment(APP_SECRET_KEY=secret))


def test_production_accepts_strong_app_secret():
    assert validate_environment(production_environment())["APP_SECRET_KEY"].startswith("G7v!")


@pytest.mark.parametrize(
    "overrides",
    [
        {"APP_SECRET_KEY": "change-me"},
        {"R2_ENABLED": "true", "R2_ACCESS_KEY_ID": ""},
        {"RESEND_ENABLED": "true", "RESEND_API_KEY": "example"},
    ],
)
def test_production_environment_rejects_missing_or_insecure_values(overrides):
    values = production_environment(**overrides)
    with pytest.raises(ConfigurationError):
        validate_environment(values)


def test_invalid_application_environment_is_rejected():
    with pytest.raises(ConfigurationError, match="APP_ENV"):
        validate_environment({"APP_ENV": "staging"})


def test_commit_or_rollback_rolls_back_failed_commit():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    session = factory()
    session.add(User(id="u1", name="One", email="one@example.com", password_hash="hash"))
    commit_or_rollback(session)

    session.add(User(id="u2", name="Duplicate", email="one@example.com", password_hash="hash"))
    with pytest.raises(IntegrityError):
        commit_or_rollback(session)
    assert session.get(User, "u1") is not None
    close_session(session)


def test_database_driver_configuration_failure_is_explicit():
    with pytest.raises(Exception):
        create_database_engine("not-a-supported-driver://")


def test_close_session_is_idempotent():
    engine = create_engine("sqlite://")
    factory = sessionmaker(bind=engine)
    session = factory()
    close_session(session)
    close_session(session)


def test_close_session_closes_when_rollback_raises():
    class BrokenSession:
        def __init__(self):
            self.closed = False

        def rollback(self):
            raise RuntimeError("rollback failed")

        def close(self):
            self.closed = True

    session = BrokenSession()
    close_session(session)
    assert session.closed


def test_configure_disposes_old_engine(monkeypatch):
    first = create_engine("sqlite://")
    second = create_engine("sqlite://")
    disposed = []
    monkeypatch.setattr(first, "dispose", lambda: disposed.append("first"))
    monkeypatch.setattr(connection_module, "create_database_engine", lambda url=None: first)
    connection_module.configure()

    monkeypatch.setattr(connection_module, "create_database_engine", lambda url=None: second)
    connection_module.configure()
    assert disposed == ["first"]


class FailingEmail:
    def send_otp(self, email, otp, purpose):
        raise RuntimeError("email delivery failed")


def test_sqlalchemy_signup_rolls_back_user_and_otp_when_email_fails():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    auth = AuthManager(
        SQLAlchemyUserRepository(session),
        SQLAlchemyOTPRepository(session),
        SQLAlchemySessionRepository(session),
        FailingEmail(),
    )

    with pytest.raises(RuntimeError, match="email delivery failed"):
        auth.signup("Test", "test@example.com", "StrongPass1234", "StrongPass1234")

    assert session.scalar(__import__("sqlalchemy").select(User)) is None
    assert session.scalar(__import__("sqlalchemy").select(OTPVerification)) is None


class SuccessfulEmail:
    def send_otp(self, email, otp, purpose):
        pass


def test_unrelated_pending_write_is_not_committed():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    unrelated = User(
        id="unrelated",
        name="Unrelated",
        email="unrelated@example.com",
        password_hash="hash",
    )
    session.add(unrelated)
    repo = SQLAlchemyUserRepository(session)

    with pytest.raises(AuthenticationTransactionConflict, match="unrelated pending changes"):
        with repo.transaction():
            pass

    assert unrelated in session.new
    session.rollback()
    assert session.scalar(__import__("sqlalchemy").select(User).where(User.id == "unrelated")) is None


def test_successful_authentication_transaction_persists():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    auth = AuthManager(
        SQLAlchemyUserRepository(session),
        SQLAlchemyOTPRepository(session),
        SQLAlchemySessionRepository(session),
        SuccessfulEmail(),
    )

    user_id = auth.signup("Test", "test@example.com", "StrongPass1234", "StrongPass1234")

    assert session.get(User, user_id) is not None
    assert session.scalar(__import__("sqlalchemy").select(OTPVerification)) is not None


def test_clean_read_transaction_is_safely_replaced():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    session.execute(__import__("sqlalchemy").select(User))
    assert session.in_transaction()

    repo = SQLAlchemyUserRepository(session)
    with repo.transaction():
        pass

    assert not session.in_transaction()
