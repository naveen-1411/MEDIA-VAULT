import os
import time

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.database.models import Base
from backend.security.rate_limiter import (
    DatabaseRateLimiter,
    RateLimitExceeded,
    RateLimitUnavailable,
)
from backend.services.media_workflow_service import (
    MediaWorkflowService,
    ProcessingTimeout,
)


@pytest.fixture
def limiter_factory():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    from backend.time_utils import utc_now
    clock = utc_now
    return factory, lambda: DatabaseRateLimiter(factory, clock)


def test_database_rate_limit_enforcement_and_window(limiter_factory):
    factory, make_limiter = limiter_factory
    now = [__import__("datetime").datetime(2026, 1, 1)]
    limiter = DatabaseRateLimiter(factory, lambda: now[0])
    limiter.check("login:user@example.com", 2, 60)
    limiter.check("login:user@example.com", 2, 60)
    with pytest.raises(RateLimitExceeded):
        limiter.check("login:user@example.com", 2, 60)
    now[0] = now[0].__class__(2026, 1, 1, 0, 1, 1)
    limiter.check("login:user@example.com", 2, 60)


def test_database_rate_limit_shared_instances(limiter_factory):
    factory, make_limiter = limiter_factory
    make_limiter().check("otp:user-1", 2, 60)
    make_limiter().check("otp:user-1", 2, 60)
    with pytest.raises(RateLimitExceeded):
        make_limiter().check("otp:user-1", 2, 60)


def test_database_rate_limit_failure_fails_closed(tmp_path):
    limiter = DatabaseRateLimiter(lambda: (_ for _ in ()).throw(RuntimeError("db unavailable")))
    with pytest.raises(RateLimitUnavailable):
        limiter.check("login:user@example.com", 5, 60)


class HistoryStub:
    def __init__(self):
        self.rows = []

    def add(self, **kwargs):
        self.rows.append(kwargs)


def test_media_workflow_success():
    history = HistoryStub()
    result = MediaWorkflowService(history).run(
        user_id="u1",
        media_type="image",
        operation_type="encode",
        carrier_format="PNG",
        carrier_size=10,
        payload_size=2,
        processor=lambda: b"ok",
    )
    assert result == b"ok"
    assert history.rows[-1]["success"]


def test_media_workflow_actual_timeout(monkeypatch):
    monkeypatch.setenv("PROCESSING_TIMEOUT_SECONDS", "1")
    history = HistoryStub()
    with pytest.raises(ProcessingTimeout):
        MediaWorkflowService(history).run(
            user_id="u1",
            media_type="image",
            operation_type="encode",
            carrier_format="PNG",
            carrier_size=10,
            payload_size=2,
            processor=lambda: (time.sleep(5), b"late")[1],
        )
