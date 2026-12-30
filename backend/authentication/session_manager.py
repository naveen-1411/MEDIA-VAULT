"""Secure random server-side session management."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta

from backend.time_utils import utc_now

from backend.authentication.models import Session
from backend.authentication.repositories import SessionRepository


class SessionManager:
    def __init__(self, repository: SessionRepository, ttl_seconds: int = 3600, clock=utc_now, audit=None) -> None:
        self.repository = repository
        self.ttl_seconds = ttl_seconds
        self.clock = clock
        self.audit = audit

    def create(self, user_id: str) -> str:
        session_id = secrets.token_urlsafe(32)
        self.repository.save(
            Session(id=session_id, user_id=user_id, expires_at=self.clock() + timedelta(seconds=self.ttl_seconds))
        )
        return session_id

    def get_active(self, session_id: str) -> Session | None:
        session = self.repository.get(session_id)
        if not session or session.revoked or self.clock() >= session.expires_at:
            return None
        return session

    def logout(self, session_id: str) -> None:
        self.repository.revoke(session_id)
        if self.audit is not None:
            session = self.repository.get(session_id)
            self.audit.record("logout", actor_user_id=session.user_id if session else None, resource_type="authentication")
