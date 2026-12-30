"""Stored-file metadata repository."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database.connection import commit_or_rollback
from backend.database.models import StoredFile


class StoredFileRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def create(self, *, id: str, owner_user_id: str, object_key: str, original_filename: str,
               media_category: str, mime_type: str, file_size: int, checksum_sha256: str,
               expires_at: datetime | None = None) -> StoredFile:
        row = StoredFile(
            id=id, owner_user_id=owner_user_id, object_key=object_key,
            original_filename=original_filename, media_category=media_category,
            mime_type=mime_type, file_size=file_size, checksum_sha256=checksum_sha256,
            expires_at=expires_at,
        )
        self.session.add(row)
        commit_or_rollback(self.session)
        return row

    def get(self, file_id: str) -> StoredFile | None:
        return self.session.get(StoredFile, file_id)

    def for_owner(self, owner_user_id: str) -> list[StoredFile]:
        return list(self.session.scalars(
            select(StoredFile).where(
                StoredFile.owner_user_id == owner_user_id,
                StoredFile.deleted.is_(False),
            ).order_by(StoredFile.created_at.desc())
        ))

    def owned_by(self, file_id: str, owner_user_id: str) -> StoredFile | None:
        return self.session.scalar(
            select(StoredFile).where(
                StoredFile.id == file_id,
                StoredFile.owner_user_id == owner_user_id,
                StoredFile.deleted.is_(False),
            )
        )

    def mark_deleted(self, file_id: str) -> None:
        row = self.session.get(StoredFile, file_id)
        if row:
            row.deleted = True
            commit_or_rollback(self.session)

    def expired(self, now: datetime) -> list[StoredFile]:
        return list(self.session.scalars(
            select(StoredFile).where(
                StoredFile.deleted.is_(False),
                StoredFile.expires_at.is_not(None),
                StoredFile.expires_at <= now,
            )
        ))
