"""Secure hashed OTP generation and verification."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta

from backend.authentication.models import OTPRecord
from backend.authentication.repositories import OTPRepository
from backend.time_utils import utc_now


class OTPManager:
    def __init__(self, repository: OTPRepository, clock=utc_now) -> None:
        self.repository = repository
        self.clock = clock

    def issue(self, user_id: str, purpose: str, ttl_seconds: int = 300) -> str:
        latest = self.repository.latest(user_id, purpose)
        if latest and latest.active and (self.clock() - latest.sent_at).total_seconds() < 60:
            raise ValueError("Please wait before requesting another OTP")
        self.repository.invalidate(user_id, purpose)
        otp = f"{secrets.randbelow(1_000_000):06d}"
        salt = secrets.token_bytes(16)
        now = self.clock()
        record = OTPRecord(
            id=str(uuid.uuid4()),
            user_id=user_id,
            purpose=purpose,
            otp_salt=salt,
            otp_hash=self._hash(otp, salt),
            expires_at=now + timedelta(seconds=ttl_seconds),
            sent_at=now,
        )
        self.repository.save(record)
        return otp

    def verify(self, user_id: str, purpose: str, otp: str, max_attempts: int = 5) -> bool:
        record = self.repository.latest(user_id, purpose)
        if not record or not record.active:
            return False
        now = self.clock()
        if now >= record.expires_at:
            record.active = False
            return False
        if record.attempts >= max_attempts:
            record.active = False
            return False
        record.attempts += 1
        if hmac.compare_digest(record.otp_hash, self._hash(otp, record.otp_salt)):
            record.active = False
            update = getattr(self.repository, "update", None)
            if update:
                update(record)
            return True
        if record.attempts >= max_attempts:
            record.active = False
        update = getattr(self.repository, "update", None)
        if update:
            update(record)
        return False

    @staticmethod
    def _hash(otp: str, salt: bytes) -> bytes:
        return hashlib.pbkdf2_hmac("sha256", otp.encode("ascii"), salt, 100_000)
