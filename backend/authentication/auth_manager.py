"""Authentication application service; repository based and UI independent."""

from __future__ import annotations

import re
import uuid
from contextlib import nullcontext
from datetime import datetime
from typing import Protocol

from sqlalchemy.exc import IntegrityError

from backend.authentication.models import User
from backend.authentication.otp_manager import OTPManager
from backend.authentication.permissions import role_for_email
from backend.authentication.repositories import OTPRepository, SessionRepository, UserRepository
from backend.authentication.session_manager import SessionManager
from backend.security.password_security import hash_password, verify_password
from backend.security.rate_limiter import (
    InMemoryRateLimiter,
    RateLimitExceeded,
    RateLimitUnavailable,
)
from backend.security.audit_logger import AuditLogger
from backend.time_utils import utc_now


class EmailSender(Protocol):
    def send_otp(self, email: str, otp: str, purpose: str) -> None: ...


class AuthenticationError(Exception):
    pass


class AuthManager:
    def __init__(
        self,
        users: UserRepository,
        otps: OTPRepository,
        sessions: SessionRepository,
        email_sender: EmailSender,
        limiter: InMemoryRateLimiter | None = None,
        clock=utc_now,
        audit: AuditLogger | None = None,
    ) -> None:
        self.users = users
        self.otps = otps
        self.email_sender = email_sender
        self.otp_manager = OTPManager(otps, clock)
        self.limiter = limiter or InMemoryRateLimiter(clock)
        self.audit = audit or AuditLogger()
        self.session_manager = SessionManager(sessions, clock=clock, audit=self.audit)

    def signup(self, name: str, email: str, password: str, confirmation: str) -> str:
        normalized_email = self.normalize_email(email)
        try:
            with self._repository_transaction():
                self._limit("signup:" + normalized_email, 5, 900)
                self._validate_signup(name, normalized_email, password, confirmation)
                if self.users.get_by_email(normalized_email):
                    raise AuthenticationError("Email is already registered")
                user = User(
                    id=str(uuid.uuid4()),
                    name=name.strip(),
                    email=normalized_email,
                    password_hash=hash_password(password),
                    role=role_for_email(normalized_email),
                )
                self.users.add(user)
                otp = self.otp_manager.issue(user.id, "verify")
                self.email_sender.send_otp(user.email, otp, "verify")
                self.audit.record("registration", actor_user_id=user.id, resource_type="authentication")
                return user.id
        except (IntegrityError, ValueError) as exc:
            raise AuthenticationError("Email is already registered") from exc

    def resend_verification(self, user_id: str) -> None:
        with self._repository_transaction():
            self._limit("resend:" + user_id, 3, 3600)
            user = self.users.get_by_id(user_id)
            if not user or user.verified:
                return
            otp = self.otp_manager.issue(user.id, "verify")
            self.email_sender.send_otp(user.email, otp, "verify")
            self.audit.record("otp_resend", actor_user_id=user.id, resource_type="authentication")

    def verify_email(self, user_id: str, otp: str) -> bool:
        with self._repository_transaction():
            self._limit("otp:" + user_id, 10, 900)
            if self.otp_manager.verify(user_id, "verify", otp):
                self.users.mark_verified(user_id)
                self.audit.record("otp_verification.success", actor_user_id=user_id, resource_type="authentication")
                return True
            self.audit.record("otp_verification.failure", actor_user_id=user_id, resource_type="authentication")
            return False

    def login(self, email: str, password: str) -> str:
        normalized_email = self.normalize_email(email)
        self._limit("login:" + normalized_email, 5, 900)
        user = self.users.get_by_email(normalized_email)
        valid = bool(
            user
            and user.verified
            and user.account_status == "active"
            and verify_password(user.password_hash, password)
        )
        if not valid:
            self.audit.record("login.failure", resource_type="authentication")
            raise AuthenticationError("Invalid email or password")
        self.audit.record("login.success", actor_user_id=user.id, resource_type="authentication")
        return self.session_manager.create(user.id)

    def restore_session(self, session_id: str) -> User | None:
        active_session = self.session_manager.get_active(session_id)
        if active_session is None:
            return None
        user = self.users.get_by_id(active_session.user_id)
        if (
            user is None
            or not user.verified
            or getattr(user, "account_status", "active") != "active"
        ):
            self.session_manager.logout(session_id)
            return None
        return user

    def request_password_reset(self, email: str) -> None:
        with self._repository_transaction():
            normalized_email = self.normalize_email(email)
            self._limit("reset:" + normalized_email, 5, 3600)
            user = self.users.get_by_email(normalized_email)
            if not user:
                return
            try:
                otp = self.otp_manager.issue(user.id, "reset")
                self.email_sender.send_otp(user.email, otp, "reset")
            except ValueError as exc:
                raise AuthenticationError(str(exc)) from exc
            except RuntimeError:
                raise
            self.audit.record("password_reset.request", actor_user_id=user.id, resource_type="authentication")

    def reset_password(self, email: str, otp: str, password: str, confirmation: str) -> bool:
        with self._repository_transaction():
            normalized_email = self.normalize_email(email)
            self._limit("reset-verify:" + normalized_email, 10, 900)
            user = self.users.get_by_email(normalized_email)
            if not user or not self.otp_manager.verify(user.id, "reset", otp):
                return False
            self._validate_password(password, confirmation)
            self.users.update_password(user.id, hash_password(password))
            self.audit.record("password_reset.success", actor_user_id=user.id, resource_type="authentication")
            return True

    def _repository_transaction(self):
        transaction = getattr(self.users, "transaction", None)
        return transaction() if transaction is not None else nullcontext()

    def _limit(self, key: str, limit: int, seconds: int) -> None:
        try:
            self.limiter.check(key, limit, seconds)
        except RateLimitExceeded as exc:
            raise AuthenticationError("Too many requests") from exc
        except RateLimitUnavailable as exc:
            raise AuthenticationError("Authentication temporarily unavailable") from exc

    @staticmethod
    def normalize_email(email: str) -> str:
        return email.strip().lower()

    @staticmethod
    def _validate_signup(name: str, email: str, password: str, confirmation: str) -> None:
        if not name.strip():
            raise AuthenticationError("Name is required")
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", AuthManager.normalize_email(email)):
            raise AuthenticationError("Invalid email")
        AuthManager._validate_password(password, confirmation)

    @staticmethod
    def _validate_password(password: str, confirmation: str) -> None:
        if password != confirmation:
            raise AuthenticationError("Passwords do not match")
        if (
            len(password) < 8
            or not any(character.isupper() for character in password)
            or not any(character.islower() for character in password)
            or not any(character.isdigit() for character in password)
        ):
            raise AuthenticationError(
                "Password must be at least 8 characters and include uppercase, lowercase, and digit characters."
            )
