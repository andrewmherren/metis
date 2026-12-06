"""The recorder: builds events from the current context and hands them to the sink."""

import json
import logging
import re
import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from app.audit.context import current
from app.audit.redaction import AuditLevel, redact
from app.audit.sinks import AuditEvent, AuditSink, NullSink

logger = logging.getLogger(__name__)

# Ids in text the event carries (a request's path, an error's summary): replaced below Full.
_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


class Kind(StrEnum):
    REQUEST = "request"  # a state-changing API call
    LLM_CALL = "llm_call"  # one model call: task, model, timing (+ prompt/output at "full")
    DECISION = "decision"  # what the engine picked next, and the state it picked from
    RESULT = "result"  # a finished check: score and standing before → after
    ACTION = "action"  # the learner steered: clicked a concept, chose a branch, moved on
    GENERATION = "generation"  # curriculum map generation started / finished / failed
    ERROR = "error"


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
    ) -> None:
        """Record an event at the current learner's level (or the default outside any
        learner's request)."""
        ctx = current()
        level = ctx.level if ctx.level is not None else self.level
        if level is AuditLevel.OFF:
            return
        payload = dict(data or {})
        if sensitive:
            payload.update(redact(sensitive, level))
        # Anonymous (standard) keeps what the app decided but nothing that leads back to the
        # learner: no learner, map or lesson ids, in the columns or in the text (D27).
        full = level is AuditLevel.FULL
        event = AuditEvent(
            occurred_at=datetime.now(UTC),
            kind=kind.value,
            summary=summary if full else _without_ids(summary),
            request_id=ctx.request_id,
            curriculum_id=(curriculum_id or ctx.curriculum_id) if full else None,
            lesson_id=(lesson_id or ctx.lesson_id) if full else None,
            learner_id=ctx.learner_id if full else None,
            duration_ms=duration_ms,
            data=_jsonable(payload) if full else _without_ids(_jsonable(payload)),
        )
        try:
            self.sink.write(event)
        except Exception:  # an audit failure must never break the app
            logger.warning("Failed to write audit event %s", kind, exc_info=True)


def _jsonable(value: dict[str, Any]) -> dict[str, Any]:
    return json.loads(json.dumps(value, default=str))


def _without_ids(value: Any) -> Any:
    """Every id in strings, keys included, replaced with `<id>`; anything else as it was."""
    if isinstance(value, str):
        return _UUID.sub("<id>", value)
    if isinstance(value, dict):
        return {_without_ids(k): _without_ids(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_without_ids(v) for v in value]
    return value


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
