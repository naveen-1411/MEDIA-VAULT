"""SQLAlchemy engine and session configuration."""

from __future__ import annotations

import os
from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker


def database_url() -> str:
    url = os.getenv("DATABASE_URL")
    if url:
        return url
    return "sqlite:///./steganography.db"


def create_database_engine(url: str | None = None) -> Engine:
    resolved = url or database_url()
    if resolved.startswith("postgresql"):
        return create_engine(
            resolved,
            pool_pre_ping=True,
            pool_size=int(os.getenv("DB_POOL_SIZE", "5")),
            max_overflow=int(os.getenv("DB_MAX_OVERFLOW", "10")),
            pool_recycle=int(os.getenv("DB_POOL_RECYCLE_SECONDS", "300")),
        )
    if resolved.startswith("sqlite"):
        return create_engine(
            resolved,
            connect_args={"check_same_thread": False, "timeout": 30},
            pool_pre_ping=True,
        )
    return create_engine(resolved, pool_pre_ping=True)


engine = None
SessionLocal = None


def configure(url: str | None = None) -> sessionmaker:
    global engine, SessionLocal
    new_engine = create_database_engine(url)
    new_session_local = sessionmaker(
        bind=new_engine,
        autoflush=False,
        expire_on_commit=False,
    )
    old_engine = engine
    engine = new_engine
    SessionLocal = new_session_local
    if old_engine is not None and old_engine is not new_engine:
        old_engine.dispose()
    return SessionLocal


def get_session() -> Iterator[Session]:
    if SessionLocal is None:
        configure()
    session = SessionLocal()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def commit_or_rollback(session: Session) -> None:
    if session.info.get("phase9_atomic_transaction"):
        try:
            session.flush()
        except Exception:
            session.rollback()
            raise
        return
    try:
        session.commit()
    except Exception:
        session.rollback()
        raise


def close_session(session: Session | None) -> None:
    if session is None:
        return
    try:
        try:
            session.rollback()
        except Exception:
            pass
    finally:
        try:
            session.close()
        except Exception:
            pass
