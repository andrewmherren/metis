"""Correlation ids carried implicitly through a request (or background job).

Context variables follow the call into FastAPI's threadpool, so deep code (like the LLM
wrapper) can tag events with the request and curriculum without passing ids around.
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace

from app.domain import AuditLevel


@dataclass(frozen=True, slots=True)
class AuditContext:
    request_id: str | None = None
    curriculum_id: uuid.UUID | None = None
    lesson_id: uuid.UUID | None = None
    # How much this learner lets the audit trail record (their setting, TECH_SPEC D27);
    # None outside any learner's request, where the recorder's default applies.
    level: AuditLevel | None = None


# AuditContext is frozen, so sharing one default instance is safe.
_current: ContextVar[AuditContext] = ContextVar("audit_context", default=AuditContext())  # noqa: B039


def current() -> AuditContext:
    return _current.get()


@contextmanager
def bind(**ids) -> Iterator[AuditContext]:
    """Add ids to the audit context for the duration of the block."""
    token = _current.set(replace(_current.get(), **ids))
    try:
        yield _current.get()
    finally:
        _current.reset(token)


def set_ids(**ids) -> None:
    """Add ids for the rest of the current context (e.g. once a curriculum is known)."""
    _current.set(replace(_current.get(), **ids))
