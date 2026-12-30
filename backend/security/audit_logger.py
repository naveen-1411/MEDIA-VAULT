"""Small, fail-safe security audit logging."""

from __future__ import annotations

import logging
import os
import re
from typing import Any

from backend.time_utils import utc_now


SENSITIVE_KEY_RE = re.compile(
    r"(password|passphrase|secret|otp|token|key|payload|content)",
    re.IGNORECASE,
)


def redact(value: Any, key: str = "") -> Any:
    if SENSITIVE_KEY_RE.search(key):
        return "[REDACTED]"
    if isinstance(value, dict):
        return {str(k): redact(v, str(k)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(item) for item in value]
    if isinstance(value, str):
        return re.sub(r"[\r\n\t]", " ", value)[:500]
    return value


class AuditLogger:
    def __init__(self, logger: logging.Logger | None = None) -> None:
        level_name = os.getenv("AUDIT_LOG_LEVEL", "INFO").upper()
        level = getattr(logging, level_name, logging.INFO)
        self.logger = logger or logging.getLogger("security.audit")
        self.logger.setLevel(level)

    def record(
        self,
        event: str,
        *,
        actor_user_id: str | None = None,
        resource_type: str = "application",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        safe_event = re.sub(r"[^\w.-]", "_", str(event))[:100]
        safe_actor = re.sub(r"[^\w.-]", "_", actor_user_id or "")[:36] or None
        safe_resource = re.sub(r"[^\w.-]", "_", resource_type)[:100]
        safe_metadata = redact(metadata or {})
        try:
            self.logger.info(
                "audit_event=%s actor=%s resource=%s metadata=%r timestamp=%s",
                safe_event,
                safe_actor or "-",
                safe_resource,
                safe_metadata,
                utc_now().isoformat(),
            )
        except Exception:
            # Audit failures must never make security or application workflows fail.
            return
