"""Retention: keep the audit trail bounded. Open dev notes are kept until resolved."""

from datetime import datetime, timedelta
from typing import cast

from sqlalchemy import CursorResult, and_, delete
from sqlalchemy.orm import Session

from app.audit.recorder import Kind
from app.models import AuditEventRow


def purge_expired(session: Session, retention_days: int, now: datetime) -> int:
    """Delete events older than the retention window; returns how many were removed."""
    cutoff = now - timedelta(days=retention_days)
    is_open_note = and_(
        AuditEventRow.kind == Kind.DEV_NOTE.value, AuditEventRow.resolved_at.is_(None)
    )
    result = cast(
        CursorResult,
        session.execute(
            delete(AuditEventRow).where(AuditEventRow.occurred_at < cutoff, ~is_open_note)
        ),
    )
    session.commit()
    return result.rowcount or 0
