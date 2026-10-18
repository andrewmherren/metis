"""The context of one request (or background job): its ids and the learner's audit level.

One mutable `AuditContext` per request (review A3). The middleware binds it; dependencies
and use cases fill it in with `set_ids` (the learner's level, the curriculum, the lesson).
Context variables are copied into child tasks and FastAPI's threadpool, but the copy still
points at the same object, so what the endpoint learns is visible to the middleware and
the error handlers afterwards (review B1, B2). Deep code (like the LLM wrapper) reads it
to tag events without passing ids around.
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, fields, replace

from app.domain import AuditLevel


@dataclass(slots=True)
class AuditContext:
    request_id: str | None = None
    curriculum_id: uuid.UUID | None = None
    lesson_id: uuid.UUID | None = None
    learner_id: uuid.UUID | None = None  # whose request it is, when known (review S26)
    # How much this learner lets the audit trail record (their setting, TECH_SPEC D27);
    # None outside any learner's request, where the recorder's default applies.
    level: AuditLevel | None = None


_EMPTY = AuditContext()  # stand-in outside any bound context; never mutated
_current: ContextVar[AuditContext | None] = ContextVar("audit_context", default=None)


def current() -> AuditContext:
    return _current.get() or _EMPTY


@contextmanager
def bind(**ids) -> Iterator[AuditContext]:
    """A new context for a request or job: the current one's ids plus these.

    Changes made inside it with `set_ids`, from any task or thread the work runs in, land
    on the object yielded here."""
    ctx = replace(current(), **ids)
    token = _current.set(ctx)
    try:
        yield ctx
    finally:
        _current.reset(token)


@contextmanager
def use(ctx: AuditContext) -> Iterator[AuditContext]:
    """Re-enter a context bound earlier (e.g. an error handler outside the middleware)."""
    token = _current.set(ctx)
    try:
        yield ctx
    finally:
        _current.reset(token)


def set_ids(**ids) -> None:
    """Fill in ids for the rest of the request or job (e.g. once a curriculum is known)."""
    unknown = set(ids) - {f.name for f in fields(AuditContext)}
    if unknown:
        raise TypeError(f"Unknown audit context fields: {sorted(unknown)}")
    ctx = _current.get()
    if ctx is None:  # outside any bound context: start one, for this context only
        _current.set(AuditContext(**ids))
        return
    for name, value in ids.items():
        setattr(ctx, name, value)
