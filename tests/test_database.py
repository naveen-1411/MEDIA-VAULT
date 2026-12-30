"""SQLite-faithful tests for SQLAlchemy repositories and database configuration."""

from datetime import timedelta

from backend.time_utils import utc_now

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from backend.authentication.models import OTPRecord, Session as DomainSession, User
from backend.database.history_repository import HistoryRepository
from backend.database.models import Base
from backend.database.user_repository import (
    SQLAlchemyOTPRepository,
    SQLAlchemySessionRepository,
    SQLAlchemyUserRepository,
)


@pytest.fixture
def db_session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory() as session:
        yield session


def test_models_create_expected_tables(db_session):
    tables = set(inspect(db_session.get_bind()).get_table_names())
    assert {
        "users", "otp_verifications", "sessions", "operation_history",
        "processing_jobs", "audit_logs",
    }.issubset(tables)


def test_user_persistence(db_session):
    repo = SQLAlchemyUserRepository(db_session)
    repo.add(User("u1", "Test", "Test@Example.com", "$argon2id$hash", "user", False))
    user = repo.get_by_email("test@example.com")
    assert user is not None
    assert user.name == "Test"


def test_normalized_unique_email(db_session):
    repo = SQLAlchemyUserRepository(db_session)
    repo.add(User("u1", "Test", "test@example.com", "hash"))
    with pytest.raises((IntegrityError, ValueError)):
        repo.add(User("u2", "Test", "TEST@example.com", "hash"))


def test_otp_persistence_and_replay(db_session):
    repo = SQLAlchemyUserRepository(db_session)
    repo.add(User("u1", "Test", "test@example.com", "hash"))
    otp_repo = SQLAlchemyOTPRepository(db_session)
    record = OTPRecord(
        "o1", "u1", "verify", b"salt", b"hash",
        utc_now() + timedelta(minutes=5), utc_now(),
    )
    otp_repo.save(record)
    loaded = otp_repo.latest("u1", "verify")
    assert loaded is not None
    otp_repo.invalidate("u1", "verify")
    replacement = OTPRecord(
        "o2", "u1", "verify", b"salt2", b"hash2",
        utc_now() + timedelta(minutes=5), utc_now(),
    )
    otp_repo.save(replacement)
    latest = otp_repo.latest("u1", "verify")
    assert latest is not None
    assert latest.id == "o2"


def test_session_persistence_and_revocation(db_session):
    repo = SQLAlchemyUserRepository(db_session)
    repo.add(User("u1", "Test", "test@example.com", "hash"))
    sessions = SQLAlchemySessionRepository(db_session)
    sessions.save(DomainSession("secret-session", "u1", utc_now() + timedelta(hours=1)))
    assert sessions.get("secret-session") is not None
    assert db_session.execute(
        __import__("sqlalchemy").text("select count(*) from sessions")
    ).scalar_one() == 1
    sessions.revoke("secret-session")
    assert sessions.get("secret-session").revoked


def test_history_ownership(db_session):
    repo = SQLAlchemyUserRepository(db_session)
    repo.add(User("u1", "Test", "test@example.com", "hash"))
    repo.add(User("u2", "Other", "other@example.com", "hash"))
    history = HistoryRepository(db_session)
    history.add(
        user_id="u1", media_type="image", operation_type="embed", algorithm="LSB",
        input_metadata={"size": 10}, output_metadata={"size": 11},
        processing_duration_ms=1, success=True,
    )
    assert len(history.for_user("u1", "u1")) == 1
    with pytest.raises(PermissionError):
        history.for_user("u2", "u1")
    assert len(history.for_admin("admin")) == 1


def test_transaction_rollback(db_session):
    repo = SQLAlchemyUserRepository(db_session)
    repo.add(User("u1", "Test", "test@example.com", "hash"))
    db_session.begin_nested()
    repo.session.add(__import__("backend.database.models", fromlist=["User"]).User(
        id="u2", name="Duplicate", email="test@example.com",
        password_hash="hash", role="user", account_status="active",
    ))
    with pytest.raises(IntegrityError):
        repo.session.commit()
    db_session.rollback()
    assert repo.get_by_id("u1") is not None
