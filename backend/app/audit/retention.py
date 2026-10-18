"""Retention: keep the audit trail bounded."""

from datetime import datetime, timedelta
from typing import cast

from sqlalchemy import CursorResult, delete
from sqlalchemy.orm import Session

from app.models import AuditEventRow


def purge_expired(session: Session, retention_days: int, now: datetime) -> int:
    """Delete events older than the retention window; returns how many were removed.
    (Feedback lives in its own table and isn't purged with the trail.)"""
    cutoff = now - timedelta(days=retention_days)
    result = cast(
        CursorResult,
        session.execute(delete(AuditEventRow).where(AuditEventRow.occurred_at < cutoff)),
    )
    session.commit()
    return result.rowcount or 0
