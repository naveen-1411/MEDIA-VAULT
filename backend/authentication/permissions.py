"""Server-side role authorization."""

import os


def admin_emails() -> set[str]:
    return {item.strip().lower() for item in os.getenv("ADMIN_EMAILS", "").split(",") if item.strip()}


def role_for_email(email: str) -> str:
    return "admin" if email.lower() in admin_emails() else "user"


def require_role(user_role: str, required: str) -> None:
    if user_role != required:
        raise PermissionError("Forbidden")
