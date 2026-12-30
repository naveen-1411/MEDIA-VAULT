"""Role authorization tests."""

from backend.authentication.permissions import require_role, role_for_email


def test_admin_from_trusted_environment(monkeypatch):
    monkeypatch.setenv("ADMIN_EMAILS", "Admin@example.com")
    assert role_for_email("admin@example.com") == "admin"
    require_role("admin", "admin")


def test_normal_user_cannot_self_register_as_admin(monkeypatch):
    monkeypatch.setenv("ADMIN_EMAILS", "trusted@example.com")
    assert role_for_email("normal@example.com") == "user"


def test_normal_user_admin_access_denied():
    try:
        require_role("user", "admin")
    except PermissionError:
        return
    raise AssertionError("Normal user received admin authorization")
