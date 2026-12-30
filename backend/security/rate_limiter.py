"""Authentication rate limiting."""

from collections import defaultdict
from datetime import datetime, timedelta

from backend.time_utils import utc_now
import hashlib
import hmac
import os

from sqlalchemy.orm import Session


class RateLimitExceeded(Exception):
    pass


class InMemoryRateLimiter:
    def __init__(self, clock=utc_now) -> None:
        self.clock = clock
        self.events: dict[str, list[datetime]] = defaultdict(list)

    def check(self, key: str, limit: int, window_seconds: int) -> None:
        now = self.clock()
        cutoff = now.timestamp() - window_seconds
        events = [timestamp for timestamp in self.events[key] if timestamp.timestamp() > cutoff]
        if len(events) >= limit:
            raise RateLimitExceeded("Too many requests")
        events.append(now)
        self.events[key] = events


class RateLimitUnavailable(RuntimeError):
    pass


def normalize_identifier(identifier: str) -> str:
    return " ".join(identifier.strip().lower().split())


def identifier_digest(identifier: str) -> str:
    normalized = normalize_identifier(identifier)
    key = os.getenv("RATE_LIMIT_HASH_KEY", "local-development-rate-limit-key").encode("utf-8")
    return hmac.new(key, normalized.encode("utf-8"), hashlib.sha256).hexdigest()


class DatabaseRateLimiter:
    """Atomic fixed-window limiter shared by application instances."""

    def __init__(self, session_factory, clock=utc_now) -> None:
        self.session_factory = session_factory
        self.clock = clock

    def check(self, key: str, limit: int, window_seconds: int) -> None:
        scope, separator, identifier = key.partition(":")
        if not separator:
            raise ValueError("rate-limit keys must contain a scope")
        now = self.clock()
        try:
            with self.session_factory() as session:
                dialect = session.get_bind().dialect.name
                if dialect not in ("postgresql", "sqlite"):
                    raise RateLimitUnavailable("unsupported database dialect")
                from backend.database.models import RateLimitBucket
                if dialect == "postgresql":
                    from sqlalchemy.dialects.postgresql import insert
                else:
                    from sqlalchemy.dialects.sqlite import insert

                cutoff = now - timedelta(seconds=window_seconds)
                stmt = insert(RateLimitBucket).values(
                    scope=scope,
                    identifier_hash=identifier_digest(identifier),
                    window_seconds=window_seconds,
                    window_started_at=now,
                    request_count=1,
                    updated_at=now,
                )
                if dialect == "postgresql":
                    stmt = stmt.on_conflict_do_update(
                        index_elements=["scope", "identifier_hash", "window_seconds"],
                        set_=dict(
                            window_started_at=__import__("sqlalchemy").case(
                                (
                                    RateLimitBucket.window_started_at <= cutoff,
                                    now,
                                ),
                                else_=RateLimitBucket.window_started_at,
                            ),
                            request_count=__import__("sqlalchemy").case(
                                (
                                    RateLimitBucket.window_started_at <= cutoff,
                                    1,
                                ),
                                else_=RateLimitBucket.request_count + 1,
                            ),
                            updated_at=now,
                        ),
                    )
                else:
                    stmt = stmt.on_conflict_do_update(
                        index_elements=["scope", "identifier_hash", "window_seconds"],
                        set_=dict(
                            window_started_at=__import__("sqlalchemy").case(
                                (
                                    RateLimitBucket.window_started_at <= cutoff,
                                    now,
                                ),
                                else_=RateLimitBucket.window_started_at,
                            ),
                            request_count=__import__("sqlalchemy").case(
                                (
                                    RateLimitBucket.window_started_at <= cutoff,
                                    1,
                                ),
                                else_=RateLimitBucket.request_count + 1,
                            ),
                            updated_at=now,
                        ),
                    )
                session.execute(stmt)
                session.flush()
                bucket = session.query(RateLimitBucket).filter_by(
                    scope=scope,
                    identifier_hash=identifier_digest(identifier),
                    window_seconds=window_seconds,
                ).one()
                if bucket.request_count > limit:
                    session.rollback()
                    raise RateLimitExceeded("Too many requests")
                session.commit()
        except RateLimitExceeded:
            raise
        except Exception as exc:
            raise RateLimitUnavailable("Rate limiting is temporarily unavailable") from exc
