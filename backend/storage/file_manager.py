"""Ownership-aware object metadata and R2 operations."""

from __future__ import annotations

import hashlib
import secrets
import uuid
import re
from datetime import datetime

from backend.security.file_validation import validate_upload
from backend.storage.r2_client import R2Client


class StorageAccessDenied(PermissionError):
    pass


class FileManager:
    def __init__(self, r2: R2Client, repository) -> None:
        self.r2 = r2
        self.repository = repository

    @staticmethod
    def object_key(owner_id: str, media_category: str, extension: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,36}", owner_id):
            raise StorageAccessDenied("Invalid storage owner")
        if media_category not in {"image", "audio", "video"}:
            raise StorageAccessDenied("Invalid media category")
        safe_extension = extension.lower().lstrip(".") or "bin"
        if not re.fullmatch(r"[a-z0-9]{1,10}", safe_extension):
            raise StorageAccessDenied("Invalid file extension")
        return f"{owner_id}/{media_category}/{uuid.uuid4().hex}-{secrets.token_urlsafe(18)}.{safe_extension}"

    def upload(self, owner_id: str, filename: str, data: bytes, expires_at: datetime | None = None,
               declared_mime: str | None = None):
        category, mime = validate_upload(filename, data, declared_mime)
        safe_filename = filename.replace("\x00", "").strip()
        if not safe_filename or len(safe_filename) > 255:
            raise ValueError("Invalid filename")
        key = self.object_key(owner_id, category, filename.rsplit(".", 1)[-1])
        checksum = hashlib.sha256(data).hexdigest()
        try:
            self.r2.upload(key, data, {"owner": owner_id, "media-category": category})
        except Exception:
            raise
        try:
            row = self.repository.create(
                id=str(uuid.uuid4()),
                owner_user_id=owner_id,
                object_key=key,
                original_filename=safe_filename,
                media_category=category,
                mime_type=mime,
                file_size=len(data),
                checksum_sha256=checksum,
                expires_at=expires_at,
            )
        except Exception:
            try:
                self.r2.delete(key)
            except Exception:
                pass
            raise
        return row

    def download(self, requester_id: str, file_id: str) -> bytes:
        row = self.repository.owned_by(file_id, requester_id)
        if row is None:
            raise StorageAccessDenied("Object access denied")
        data = self.r2.download(row.object_key)
        if len(data) != row.file_size or hashlib.sha256(data).hexdigest() != row.checksum_sha256:
            raise StorageAccessDenied("Stored file checksum mismatch")
        return data

    def delete(self, requester_id: str, file_id: str) -> None:
        row = self.repository.owned_by(file_id, requester_id)
        if row is None:
            raise StorageAccessDenied("Object access denied")
        self.r2.delete(row.object_key)
        self.repository.mark_deleted(file_id)

    def presigned_url(self, requester_id: str, file_id: str) -> str:
        row = self.repository.owned_by(file_id, requester_id)
        if row is None:
            raise StorageAccessDenied("Object access denied")
        return self.r2.presigned_url(row.object_key)
