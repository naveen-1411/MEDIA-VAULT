"""Operation history repository with ownership enforcement."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database.connection import commit_or_rollback
from backend.database.models import OperationHistory


class HistoryRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, *, user_id: str, media_type: str, operation_type: str, algorithm: str,
            input_metadata: dict, output_metadata: dict, processing_duration_ms: int | None,
            success: bool) -> str:
        row = OperationHistory(
            user_id=user_id,
            media_type=media_type,
            operation_type=operation_type,
            algorithm=algorithm,
            input_metadata=input_metadata,
            output_metadata=output_metadata,
            processing_duration_ms=processing_duration_ms,
            success=success,
        )
        self.session.add(row)
        commit_or_rollback(self.session)
        return row.id

    def for_user(self, requester_id: str, owner_id: str, role: str = "user") -> list[OperationHistory]:
        if role != "admin" and requester_id != owner_id:
            raise PermissionError("History access denied")
        statement = select(OperationHistory).where(OperationHistory.user_id == owner_id)
        return list(self.session.scalars(statement))

    def for_admin(self, requester_role: str) -> list[OperationHistory]:
        if requester_role != "admin":
            raise PermissionError("Admin history access denied")
        return list(self.session.scalars(select(OperationHistory)))
