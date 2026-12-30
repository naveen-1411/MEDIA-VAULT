import logging

from backend.security.audit_logger import AuditLogger


class CaptureHandler(logging.Handler):
    def __init__(self):
        super().__init__()
        self.messages = []

    def emit(self, record):
        self.messages.append(record.getMessage())


def test_audit_logger_redacts_secrets_and_control_characters():
    logger = logging.getLogger("test.audit.redaction")
    logger.handlers.clear()
    logger.propagate = False
    handler = CaptureHandler()
    logger.addHandler(handler)

    AuditLogger(logger).record(
        "login.failed",
        actor_user_id="user\nadmin",
        metadata={"password": "secret", "otp": "123456", "detail": "line1\nline2"},
    )

    message = handler.messages[-1]
    assert "secret" not in message
    assert "123456" not in message
    assert "[REDACTED]" in message
    assert "\n" not in message
