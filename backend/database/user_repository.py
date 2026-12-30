"""SQLAlchemy authentication repositories."""

from __future__ import annotations

import hashlib
from contextlib import contextmanager
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.authentication.models import OTPRecord, Session as DomainSession, User
from backend.database.connection import commit_or_rollback
from backend.database.models import OTPVerification, Session as SessionRow, User as UserRow


class AuthenticationTransactionConflict(RuntimeError):
    pass


class SQLAlchemyUserRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    @contextmanager
    def transaction(self):
        pending = bool(self.session.new or self.session.dirty or self.session.deleted)
        if pending:
            raise AuthenticationTransactionConflict(
                "Authentication transaction refused because the SQLAlchemy session "
                "contains unrelated pending changes"
            )
        if self.session.in_transaction():
            self.session.rollback()

        with self.session.begin():
            self.session.info["phase9_atomic_transaction"] = True
            try:
                yield
            finally:
                self.session.info.pop("phase9_atomic_transaction", None)

    def get_by_email(self, email: str) -> User | None:
        row = self.session.scalar(select(UserRow).where(UserRow.email == email.strip().lower()))
        return self._to_domain(row)

    def get_by_id(self, user_id: str) -> User | None:
        row = self.session.get(UserRow, user_id)
        return self._to_domain(row)

    def add(self, user: User) -> None:
        if self.get_by_email(user.email):
            raise ValueError("Email already registered")
        self.session.add(UserRow(
            id=user.id, name=user.name, email=user.email.strip().lower(),
            password_hash=user.password_hash, verified=user.verified,
            role=user.role, account_status="active",
        ))
        commit_or_rollback(self.session)

    def update_password(self, user_id: str, password_hash: str) -> None:
        row = self.session.get(UserRow, user_id)
        if row:
            row.password_hash = password_hash
            commit_or_rollback(self.session)

    def mark_verified(self, user_id: str) -> None:
        row = self.session.get(UserRow, user_id)
        if row:
            row.verified = True
            commit_or_rollback(self.session)

    @staticmethod
    def _to_domain(row: UserRow | None) -> User | None:
        if row is None:
            return None
        return User(
            row.id,
            row.name,
            row.email,
            row.password_hash,
            row.role,
            row.verified,
            row.account_status,
        )


class SQLAlchemyOTPRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def invalidate(self, user_id: str, purpose: str) -> None:
        rows = self.session.scalars(
            select(OTPVerification).where(
                OTPVerification.user_id == user_id,
                OTPVerification.purpose == purpose,
                OTPVerification.used_revoked.is_(False),
            )
        )
        for row in rows:
            row.used_revoked = True

    def save(self, record: OTPRecord) -> None:
        resend_at = record.sent_at
        self.session.add(OTPVerification(
            id=record.id,
            user_id=record.user_id,
            purpose=record.purpose,
            otp_hash=record.otp_hash,
            otp_salt=record.otp_salt,
            expires_at=record.expires_at,
            resend_at=resend_at,
            sent_at=record.sent_at,
            attempt_count=record.attempts,
            used_revoked=not record.active,
        ))
        commit_or_rollback(self.session)

    def latest(self, user_id: str, purpose: str) -> OTPRecord | None:
        row = self.session.scalar(
            select(OTPVerification)
            .where(OTPVerification.user_id == user_id, OTPVerification.purpose == purpose)
            .order_by(OTPVerification.sent_at.desc())
        )
        if row is None:
            return None
        record = OTPRecord(
            row.id, row.user_id, row.purpose, row.otp_salt, row.otp_hash,
            row.expires_at, row.sent_at, row.attempt_count, not row.used_revoked,
        )
        return record

    def update(self, record: OTPRecord) -> None:
        row = self.session.get(OTPVerification, record.id)
        if row:
            row.attempt_count = record.attempts
            row.used_revoked = not record.active
            commit_or_rollback(self.session)


class SQLAlchemySessionRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    @staticmethod
    def _identifier(value: str) -> str:
        return hashlib.sha256(value.encode()).hexdigest()

    def save(self, session: DomainSession) -> None:
        self.session.add(SessionRow(
            id=self._identifier(session.id),
            user_id=session.user_id,
            expires_at=session.expires_at,
            revoked=session.revoked,
        ))
        commit_or_rollback(self.session)

    def get(self, session_id: str) -> DomainSession | None:
        row = self.session.get(SessionRow, self._identifier(session_id))
        if row is None:
            return None
        return DomainSession(session_id, row.user_id, row.expires_at, row.revoked)

    def revoke(self, session_id: str) -> None:
        row = self.session.get(SessionRow, self._identifier(session_id))
        if row:
            row.revoked = True
            commit_or_rollback(self.session)
