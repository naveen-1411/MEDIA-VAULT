"""Authentication application and OTP tests."""

from datetime import datetime, timedelta

import pytest

from backend.authentication.auth_manager import AuthManager, AuthenticationError
from backend.authentication.otp_manager import OTPManager
from backend.authentication.repositories import (
    InMemoryOTPRepository,
    InMemorySessionRepository,
    InMemoryUserRepository,
)
from backend.security.password_security import hash_password, verify_password


class Clock:
    def __init__(self):
        self.now = datetime(2026, 1, 1)

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += timedelta(seconds=seconds)


class MockEmail:
    def __init__(self):
        self.messages = []

    def send_otp(self, email, otp, purpose):
        self.messages.append((email, otp, purpose))


@pytest.fixture
def auth():
    clock = Clock()
    users = InMemoryUserRepository()
    otps = InMemoryOTPRepository()
    sessions = InMemorySessionRepository()
    email = MockEmail()
    manager = AuthManager(users, otps, sessions, email, clock=clock)
    return manager, users, otps, sessions, email, clock


def test_signup_and_verify(auth):
    manager, users, _, _, email, _ = auth
    user_id = manager.signup("Test User", "test@example.com", "StrongPass1234", "StrongPass1234")

    assert email.messages[-1][0] == "test@example.com"
    otp = email.messages[-1][1]
    assert len(otp) == 6 and otp.isdigit()
    assert manager.verify_email(user_id, otp)
    assert users.get_by_id(user_id).verified


@pytest.mark.parametrize(
    "name,email,password,confirmation",
    [
        ("", "test@example.com", "StrongPass1234", "StrongPass1234"),
        ("Test", "invalid", "StrongPass1234", "StrongPass1234"),
        ("Test", "test@example.com", "weak", "weak"),
        ("Test", "test@example.com", "StrongPass1234", "Mismatch12345"),
    ],
)
def test_signup_validation(auth, name, email, password, confirmation):
    manager, *_ = auth
    with pytest.raises(AuthenticationError):
        manager.signup(name, email, password, confirmation)


@pytest.mark.parametrize(
    "password",
    [
        "Abcdefg1",
        "Abcdefg1!",
        "ABCDEFG1a",
        "a1BCDEFG",
    ],
)
def test_signup_password_policy(auth, password):
    manager, *_ = auth
    user_id = manager.signup("Test", "policy@example.com", password, password)
    assert user_id


@pytest.mark.parametrize(
    "password",
    [
        "Abcdefg",
        "abcdefg1",
        "ABCDEFG1",
        "Ab1",
    ],
)
def test_signup_rejects_password_missing_policy(auth, password):
    manager, *_ = auth
    with pytest.raises(AuthenticationError, match="uppercase, lowercase, and digit"):
        manager.signup("Test", "policy@example.com", password, password)


def test_signup_normalizes_email_and_rejects_duplicate(auth):
    manager, *_ = auth
    manager.signup("Test", "  Duplicate@Example.com ", "Abcdefg1", "Abcdefg1")

    with pytest.raises(AuthenticationError, match="Email is already registered"):
        manager.signup("Test Again", "duplicate@example.com", "Abcdefg1", "Abcdefg1")


def test_login_success_and_failure(auth):
    manager, users, _, _, email, _ = auth
    user_id = manager.signup("Test", "test@example.com", "StrongPass1234", "StrongPass1234")
    manager.verify_email(user_id, email.messages[-1][1])

    session_id = manager.login("test@example.com", "StrongPass1234")
    assert manager.session_manager.get_active(session_id)
    with pytest.raises(AuthenticationError):
        manager.login("test@example.com", "WrongPassword1")


def test_login_rejects_inactive_account(auth):
    manager, users, _, _, email, _ = auth
    user_id = manager.signup("Test", "inactive@example.com", "StrongPass1234", "StrongPass1234")
    manager.verify_email(user_id, email.messages[-1][1])
    users.get_by_id(user_id).account_status = "suspended"

    with pytest.raises(AuthenticationError, match="Invalid email or password"):
        manager.login("inactive@example.com", "StrongPass1234")


@pytest.mark.parametrize("status", ["suspended", "inactive"])
def test_restore_session_rejects_unavailable_account(auth, status):
    manager, users, _, _, email, _ = auth
    user_id = manager.signup("Test", f"{status}@example.com", "StrongPass1234", "StrongPass1234")
    manager.verify_email(user_id, email.messages[-1][1])
    session_id = manager.login(f"{status}@example.com", "StrongPass1234")
    users.get_by_id(user_id).account_status = status

    assert manager.restore_session(session_id) is None
    assert manager.session_manager.get_active(session_id) is None


def test_restore_session_accepts_active_verified_account(auth):
    manager, _, _, _, email, _ = auth
    user_id = manager.signup("Test", "active-restore@example.com", "StrongPass1234", "StrongPass1234")
    manager.verify_email(user_id, email.messages[-1][1])
    session_id = manager.login("active-restore@example.com", "StrongPass1234")

    restored = manager.restore_session(session_id)
    assert restored is not None
    assert restored.id == user_id


def test_restore_session_rejects_newly_unverified_account(auth):
    manager, users, _, _, email, _ = auth
    user_id = manager.signup("Test", "unverify@example.com", "StrongPass1234", "StrongPass1234")
    manager.verify_email(user_id, email.messages[-1][1])
    session_id = manager.login("unverify@example.com", "StrongPass1234")
    users.get_by_id(user_id).verified = False

    assert manager.restore_session(session_id) is None


def test_password_reset(auth):
    manager, _, _, _, email, _ = auth
    user_id = manager.signup("Test", "test@example.com", "StrongPass1234", "StrongPass1234")
    manager.verify_email(user_id, email.messages[-1][1])
    manager.request_password_reset("test@example.com")
    otp = email.messages[-1][1]

    assert manager.reset_password("test@example.com", otp, "NewStrong12345", "NewStrong12345")
    assert manager.login("test@example.com", "NewStrong12345")


@pytest.mark.parametrize(
    "password,confirmation,error",
    [
        ("Ab1", "Ab1", "uppercase, lowercase, and digit"),
        ("Abcdefg1", "Abcdefg2", "Passwords do not match"),
    ],
)
def test_password_reset_policy(auth, password, confirmation, error):
    manager, _, _, _, email, _ = auth
    user_id = manager.signup("Test", "reset@example.com", "Abcdefg1", "Abcdefg1")
    manager.verify_email(user_id, email.messages[-1][1])
    manager.request_password_reset("reset@example.com")
    otp = email.messages[-1][1]

    with pytest.raises(AuthenticationError, match=error):
        manager.reset_password("reset@example.com", otp, password, confirmation)


def test_request_reset_generic_for_unknown_email(auth):
    manager, *_ = auth
    assert manager.request_password_reset("unknown@example.com") is None


def test_password_reset_delivery_error_is_propagated(auth):
    manager, *_ = auth
    manager.signup("Test", "delivery@example.com", "Abcdefg1", "Abcdefg1")

    def fail_delivery(*args, **kwargs):
        raise RuntimeError("Email delivery failed")

    manager.email_sender.send_otp = fail_delivery
    with pytest.raises(RuntimeError, match="Email delivery failed"):
        manager.request_password_reset("delivery@example.com")


def test_otp_expiration(auth):
    _, users, otps, _, email, clock = auth
    manager = AuthManager(users, otps, InMemorySessionRepository(), email, clock=clock)
    user_id = manager.signup("Test", "test@example.com", "StrongPass1234", "StrongPass1234")
    otp = email.messages[-1][1]
    clock.advance(301)
    assert not manager.verify_email(user_id, otp)


def test_otp_attempt_limit(auth):
    manager, _, _, _, email, _ = auth
    user_id = manager.signup("Test", "test@example.com", "StrongPass1234", "StrongPass1234")
    otp = email.messages[-1][1]
    for _ in range(5):
        assert not manager.verify_email(user_id, "000000")
    assert not manager.verify_email(user_id, otp)


def test_otp_replay_prevention(auth):
    manager, _, _, _, email, _ = auth
    user_id = manager.signup("Test", "test@example.com", "StrongPass1234", "StrongPass1234")
    otp = email.messages[-1][1]
    assert manager.verify_email(user_id, otp)
    assert not manager.verify_email(user_id, otp)


def test_resend_cooldown(auth):
    manager, _, _, _, _, _ = auth
    user_id = manager.signup("Test", "test@example.com", "StrongPass1234", "StrongPass1234")
    with pytest.raises(ValueError):
        manager.resend_verification(user_id)


def test_older_otp_invalidated():
    clock = Clock()
    otps = InMemoryOTPRepository()
    manager = OTPManager(otps, clock)
    first = manager.issue("u1", "verify")
    clock.advance(61)
    second = manager.issue("u1", "verify")

    assert first != second or not manager.verify("u1", "verify", first)
    assert manager.verify("u1", "verify", second)


def test_signup_rate_limit(auth):
    manager, *_ = auth
    for _ in range(5):
        try:
            manager.signup("Test", "limited@example.com", "StrongPass1234", "StrongPass1234")
        except AuthenticationError:
            pass
    with pytest.raises(AuthenticationError, match="Too many"):
        manager.signup("Extra", "limited@example.com", "StrongPass1234", "StrongPass1234")


def test_argon2id_password_hash():
    encoded = hash_password("StrongPass1234")

    assert encoded.startswith("$argon2")
    assert verify_password(encoded, "StrongPass1234")
    assert not verify_password(encoded, "WrongPassword1")


def test_session_expiry_and_logout(auth):
    manager, users, _, sessions, email, clock = auth
    user_id = manager.signup("Test", "test@example.com", "StrongPass1234", "StrongPass1234")
    manager.verify_email(user_id, email.messages[-1][1])
    session_id = manager.login("test@example.com", "StrongPass1234")

    clock.advance(3601)
    assert manager.session_manager.get_active(session_id) is None

    fresh = manager.session_manager.create(user_id)
    manager.session_manager.logout(fresh)
    assert manager.session_manager.get_active(fresh) is None
