"""Streamlit-independent application service bootstrap helpers."""

from __future__ import annotations

import os

from sqlalchemy.orm import Session

from backend.authentication.auth_manager import AuthManager
from backend.authentication.repositories import (
    InMemoryOTPRepository,
    InMemorySessionRepository,
    InMemoryUserRepository,
)
from backend.database.connection import configure
from backend.database.models import Base
from backend.database.user_repository import (
    SQLAlchemyOTPRepository,
    SQLAlchemySessionRepository,
    SQLAlchemyUserRepository,
)
from backend.security.rate_limiter import DatabaseRateLimiter
from backend.services.email_service import EmailService


def configure_database(url: str | None = None):
    session_factory = configure(url)
    return session_factory


def build_sqlalchemy_auth(session: Session) -> AuthManager:
    limiter = DatabaseRateLimiter(lambda: Session(bind=session.get_bind()))
    return AuthManager(
        SQLAlchemyUserRepository(session),
        SQLAlchemyOTPRepository(session),
        SQLAlchemySessionRepository(session),
        EmailService(),
        limiter=limiter,
    )


def build_in_memory_auth() -> AuthManager:
    return AuthManager(
        InMemoryUserRepository(),
        InMemoryOTPRepository(),
        InMemorySessionRepository(),
        EmailService(),
    )


def ensure_local_sqlite_schema(factory) -> None:
    url = os.getenv("DATABASE_URL", "sqlite:///./steganography.db")
    if url.startswith("sqlite"):
        with factory() as session:
            Base.metadata.create_all(session.get_bind(), checkfirst=True)
