"""Argon2id account-password hashing."""

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError


_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    """Hash an account password with Argon2id."""
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """Verify an account password."""
    try:
        return _hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False
