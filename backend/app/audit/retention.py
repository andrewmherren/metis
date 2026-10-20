"""Retention: keep the audit trail, the security log and anonymous learners bounded
(TECH_SPEC D20; review S8, B6)."""

import uuid
from collections.abc import Collection
from datetime import datetime, timedelta
from typing import cast

from sqlalchemy import CursorResult, delete
from sqlalchemy.orm import Session

from app.domain import LearnerKind
from app.models import AuditEventRow, LearnerRow, SecurityEventRow


def purge_expired(session: Session, retention_days: int, now: datetime) -> int:
    """Delete audit events older than the retention window; returns how many were removed.
    (Feedback lives in its own table and isn't purged with the trail.)"""
    cutoff = now - timedelta(days=retention_days)
    return _delete(session, AuditEventRow, AuditEventRow.occurred_at < cutoff)


def purge_security_events(session: Session, retention_days: int, now: datetime) -> int:
    """The security log is kept longer than the audit trail, but not forever."""
    cutoff = now - timedelta(days=retention_days)
    return _delete(session, SecurityEventRow, SecurityEventRow.occurred_at < cutoff)


def purge_idle_anonymous(session: Session, idle_days: int, now: datetime) -> int:
    """Anonymous learners not seen for a while, with their maps and progress (deleting a
    learner cascades). Their cookie is all that ties them to anyone, and it's long gone or
    unused; keeping their answers would only be a privacy risk. Accounts are never purged."""
    cutoff = now - timedelta(days=idle_days)
    return _delete(
        session,
        LearnerRow,
        (LearnerRow.kind == LearnerKind.ANONYMOUS.value) & (LearnerRow.last_seen_at < cutoff),
    )


def forget_activity(session: Session, learner_ids: Collection[uuid.UUID]) -> int:
    """A learner's activity log, all of it: when they delete their account, or turn the log
    down (withdrawing consent, GDPR gap assessment G5, G6). Saved with the caller's commit."""
    if not learner_ids:
        return 0
    result = cast(
        CursorResult,
        session.execute(delete(AuditEventRow).where(AuditEventRow.learner_id.in_(learner_ids))),
    )
    return result.rowcount or 0


def _delete(session: Session, model: type, condition) -> int:
    result = cast(CursorResult, session.execute(delete(model).where(condition)))
    session.commit()
    return result.rowcount or 0
