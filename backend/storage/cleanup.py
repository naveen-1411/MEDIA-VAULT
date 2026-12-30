"""Safe temporary-file and expired-object cleanup."""

from __future__ import annotations

import os
import tempfile
from contextlib import contextmanager
from datetime import datetime

from pathlib import Path

from backend.time_utils import utc_now


@contextmanager
def temporary_media(suffix: str = ""):
    directory = tempfile.mkdtemp(prefix="multimedia_stego_")
    path = Path(directory)
    try:
        yield path
    finally:
        for child in path.rglob("*"):
            if child.is_file():
                child.unlink(missing_ok=True)
        for child in sorted(path.rglob("*"), reverse=True):
            if child.is_dir():
                child.rmdir()
        path.rmdir()


def cleanup_path(path: str | os.PathLike) -> None:
    target = Path(path)
    if target.is_file():
        target.unlink(missing_ok=True)
    elif target.is_dir():
        for child in target.rglob("*"):
            if child.is_file():
                child.unlink(missing_ok=True)
        for child in sorted(target.rglob("*"), reverse=True):
            if child.is_dir():
                child.rmdir()
        target.rmdir()


def cleanup_expired_objects(r2, repository, now: datetime | None = None) -> int:
    now = now or utc_now()
    cleaned = 0
    for row in repository.expired(now):
        r2.delete(row.object_key)
        repository.mark_deleted(row.id)
        cleaned += 1
    return cleaned
