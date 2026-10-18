"""Where audit events go. Swappable: the database in the app, memory in tests, nowhere when off."""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from sqlalchemy.orm import Session

from app.models import AuditEventRow


@dataclass(frozen=True)
class AuditEvent:
    occurred_at: datetime
    kind: str
    summary: str
    request_id: str | None = None
    curriculum_id: uuid.UUID | None = None
    lesson_id: uuid.UUID | None = None
    learner_id: uuid.UUID | None = None
    duration_ms: int | None = None
    data: dict[str, Any] = field(default_factory=dict)


class AuditSink(Protocol):
    def write(self, event: AuditEvent) -> None: ...


class NullSink:
    def write(self, event: AuditEvent) -> None:
        pass


class MemorySink:
    def __init__(self) -> None:
        self.events: list[AuditEvent] = []

    def write(self, event: AuditEvent) -> None:
        self.events.append(event)

    def of_kind(self, kind: str) -> list[AuditEvent]:
        return [e for e in self.events if e.kind == kind]


class DatabaseSink:
    """Writes each event in its own short transaction, so events survive request rollbacks."""

    def __init__(self, session_factory) -> None:
        self._session_factory = session_factory

    def write(self, event: AuditEvent) -> None:
        session: Session
        with self._session_factory() as session:
            session.add(
                AuditEventRow(
                    occurred_at=event.occurred_at,
                    kind=event.kind,
                    summary=event.summary,
                    request_id=event.request_id,
                    curriculum_id=event.curriculum_id,
                    lesson_id=event.lesson_id,
                    learner_id=event.learner_id,
                    duration_ms=event.duration_ms,
                    data=event.data,
                )
            )
            session.commit()
