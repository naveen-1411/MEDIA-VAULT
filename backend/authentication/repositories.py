"""Repository interfaces and in-memory implementations."""

from __future__ import annotations

from typing import Protocol

from backend.authentication.models import OTPRecord, Session, User


class UserRepository(Protocol):
    def get_by_email(self, email: str) -> User | None: ...
    def get_by_id(self, user_id: str) -> User | None: ...
    def add(self, user: User) -> None: ...
    def update_password(self, user_id: str, password_hash: str) -> None: ...
    def mark_verified(self, user_id: str) -> None: ...


class OTPRepository(Protocol):
    def invalidate(self, user_id: str, purpose: str) -> None: ...
    def save(self, record: OTPRecord) -> None: ...
    def latest(self, user_id: str, purpose: str) -> OTPRecord | None: ...
    def update(self, record: OTPRecord) -> None: ...


class SessionRepository(Protocol):
    def save(self, session: Session) -> None: ...
    def get(self, session_id: str) -> Session | None: ...
    def revoke(self, session_id: str) -> None: ...


class InMemoryUserRepository:
    def __init__(self) -> None:
        self.users: dict[str, User] = {}
        self.email_index: dict[str, str] = {}

    def get_by_email(self, email: str) -> User | None:
        user_id = self.email_index.get(email.strip().lower())
        return self.users.get(user_id) if user_id else None

    def get_by_id(self, user_id: str) -> User | None:
        return self.users.get(user_id)

    def add(self, user: User) -> None:
        normalized_email = user.email.strip().lower()
        if normalized_email in self.email_index:
            raise ValueError("Email already registered")
        user.email = normalized_email
        self.users[user.id] = user
        self.email_index[normalized_email] = user.id

    def update_password(self, user_id: str, password_hash: str) -> None:
        self.users[user_id].password_hash = password_hash

    def mark_verified(self, user_id: str) -> None:
        self.users[user_id].verified = True


class InMemoryOTPRepository:
    def __init__(self) -> None:
        self.records: dict[tuple[str, str], OTPRecord] = {}

    def invalidate(self, user_id: str, purpose: str) -> None:
        record = self.records.get((user_id, purpose))
        if record:
            record.active = False

    def save(self, record: OTPRecord) -> None:
        self.records[(record.user_id, record.purpose)] = record

    def latest(self, user_id: str, purpose: str) -> OTPRecord | None:
        return self.records.get((user_id, purpose))

    def update(self, record: OTPRecord) -> None:
        self.records[(record.user_id, record.purpose)] = record


class InMemorySessionRepository:
    def __init__(self) -> None:
        self.sessions: dict[str, Session] = {}

    def save(self, session: Session) -> None:
        self.sessions[session.id] = session

    def get(self, session_id: str) -> Session | None:
        return self.sessions.get(session_id)

    def revoke(self, session_id: str) -> None:
        session = self.sessions.get(session_id)
        if session:
            session.revoked = True
