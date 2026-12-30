"""Environment configuration validation."""

from __future__ import annotations

import os
import math


class ConfigurationError(RuntimeError):
    pass


_INSECURE_VALUES = {"", "change-me", "changeme", "example", "test"}
_TRUE_VALUES = {"1", "true", "yes", "on"}
_FALSE_VALUES = {"0", "false", "no", "off"}


def _feature_enabled(values: dict[str, str], name: str) -> bool:
    raw = values.get(name)
    if raw is None or not raw.strip():
        raise ConfigurationError(
            f"{name} must be explicitly configured in production"
        )
    normalized = raw.strip().lower()
    if normalized in _TRUE_VALUES:
        return True
    if normalized in _FALSE_VALUES:
        return False
    raise ConfigurationError(
        f"{name} must be one of: true, false"
    )


def _valid_app_secret(value: str) -> bool:
    if len(value) < 32:
        return False
    lower = value.lower()
    if lower in _INSECURE_VALUES or len(set(value)) < 12:
        return False
    frequencies = [value.count(char) / len(value) for char in set(value)]
    entropy = -sum(frequency * math.log2(frequency) for frequency in frequencies)
    return entropy >= 3.5


def application_environment(environ: dict[str, str] | None = None) -> str:
    values = os.environ if environ is None else environ
    return values.get("APP_ENV", "development").strip().lower() or "development"


def validate_environment(environ: dict[str, str] | None = None) -> dict[str, str]:
    values = os.environ if environ is None else environ
    environment = application_environment(values)
    if environment not in {"development", "production", "test"}:
        raise ConfigurationError(
            "APP_ENV must be one of: development, production, test"
        )
    if environment != "production":
        return dict(values)

    missing = [
        name for name in ("DATABASE_URL", "APP_SECRET_KEY", "RATE_LIMIT_HASH_KEY")
        if not values.get(name, "").strip()
    ]
    if missing:
        raise ConfigurationError(
            "Missing required production configuration: " + ", ".join(missing)
        )

    app_secret = values["APP_SECRET_KEY"].strip()
    if not _valid_app_secret(app_secret):
        raise ConfigurationError(
            "APP_SECRET_KEY is not strong enough for production"
        )
    if values["RATE_LIMIT_HASH_KEY"].strip().lower() in _INSECURE_VALUES:
        raise ConfigurationError(
            "RATE_LIMIT_HASH_KEY is not configured securely for production"
        )

    if values.get("DATABASE_URL", "").strip().lower().startswith("sqlite"):
        raise ConfigurationError(
            "SQLite is only supported for local development; configure PostgreSQL for production"
        )

    r2_enabled = _feature_enabled(values, "R2_ENABLED")
    resend_enabled = _feature_enabled(values, "RESEND_ENABLED")
    if r2_enabled:
        r2_required = (
            "R2_ENDPOINT_URL",
            "R2_ACCESS_KEY_ID",
            "R2_SECRET_ACCESS_KEY",
            "R2_BUCKET_NAME",
        )
        missing_r2 = [
            name for name in r2_required
            if not values.get(name, "").strip()
            or values[name].strip().lower() in _INSECURE_VALUES
        ]
        if missing_r2:
            raise ConfigurationError(
                "R2_ENABLED requires configuration: " + ", ".join(missing_r2)
            )
    if resend_enabled:
        resend_required = ("RESEND_API_KEY", "RESEND_FROM_EMAIL")
        missing_resend = [
            name for name in resend_required
            if not values.get(name, "").strip()
            or values[name].strip().lower() in _INSECURE_VALUES
        ]
        if missing_resend:
            raise ConfigurationError(
                "RESEND_ENABLED requires configuration: " + ", ".join(missing_resend)
            )

    admin_emails = values.get("ADMIN_EMAILS", "").strip()
    if not admin_emails:
        raise ConfigurationError(
            "ADMIN_EMAILS is required in production; leave it empty only for development"
        )
    return dict(values)
