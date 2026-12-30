"""Authentication domain models."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal


@dataclass
class User:
    id: str
    name: str
    email: str
    password_hash: str
    role: Literal["user", "admin"] = "user"
    verified: bool = False
    account_status: str = "active"


@dataclass
class OTPRecord:
    id: str
    user_id: str
    purpose: Literal["verify", "reset"]
    otp_salt: bytes
    otp_hash: bytes
    expires_at: datetime
    sent_at: datetime
    attempts: int = 0
    active: bool = True


@dataclass
class Session:
    id: str
    user_id: str
    expires_at: datetime
    revoked: bool = False
