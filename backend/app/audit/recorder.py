"""The recorder: builds events from the current context and hands them to the sink."""

import json
import logging
import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from app.audit.context import current
from app.audit.redaction import AuditLevel, redact
from app.audit.sinks import AuditEvent, AuditSink, NullSink

logger = logging.getLogger(__name__)


class Kind(StrEnum):
    REQUEST = "request"  # a state-changing API call
    LLM_CALL = "llm_call"  # one model call: task, model, timing (+ prompt/output at "full")
    DECISION = "decision"  # what the engine picked next, and the state it picked from
    RESULT = "result"  # a finished check: score and standing before → after
    ACTION = "action"  # the learner steered: clicked a concept, chose a branch, moved on
    GENERATION = "generation"  # curriculum map generation started / finished / failed
    ERROR = "error"
    DEV_NOTE = "dev_note"  # a note Drew left in the UI about odd behavior


class Recorder:
    def __init__(self, sink: AuditSink, level: AuditLevel) -> None:
        self.sink = sink
        self.level = level

    def record(
        self,
        kind: Kind,
        summary: str,
        *,
        data: dict[str, Any] | None = None,
        sensitive: dict[str, Any] | None = None,
        duration_ms: int | None = None,
        curriculum_id: uuid.UUID | None = None,
        lesson_id: uuid.UUID | None = None,
        always: bool = False,
    ) -> None:
        """Record an event at the current learner's level (or the default outside any
        learner's request). `always` records even when that's off (feedback notes)."""
        ctx = current()
        level = ctx.level if ctx.level is not None else self.level
        if level is AuditLevel.OFF and not always:
            return
        payload = dict(data or {})
        if sensitive:
            payload.update(redact(sensitive, level))
        event = AuditEvent(
            occurred_at=datetime.now(UTC),
            kind=kind.value,
            summary=summary,
            request_id=ctx.request_id,
            curriculum_id=curriculum_id or ctx.curriculum_id,
            lesson_id=lesson_id or ctx.lesson_id,
            duration_ms=duration_ms,
            data=_jsonable(payload),
        )
        try:
            self.sink.write(event)
        except Exception:  # an audit failure must never break the app
            logger.warning("Failed to write audit event %s", kind, exc_info=True)


def _jsonable(value: dict[str, Any]) -> dict[str, Any]:
    return json.loads(json.dumps(value, default=str))


_recorder = Recorder(NullSink(), AuditLevel.OFF)


def configure(sink: AuditSink, level: AuditLevel) -> Recorder:
    """Install the process-wide recorder (at startup, or per test)."""
    global _recorder
    _recorder = Recorder(sink, level)
    return _recorder


def recorder() -> Recorder:
    return _recorder


def record(kind: Kind, summary: str, **kwargs: Any) -> None:
    _recorder.record(kind, summary, **kwargs)
