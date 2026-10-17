"""Audit trail: what the app did and why, so odd behavior can be reviewed later (TECH_SPEC D20).

Usage anywhere in the app:

    from app import audit
    audit.record(audit.Kind.DECISION, "Picked shares (new)", data={...}, sensitive={...})

`sensitive` holds learner text, prompts and model output; it's stored only at AUDIT_LEVEL
"full" and reduced to a length marker otherwise. Recording never raises: a failing audit
write must not break learning.
"""

from app.audit.context import bind, current
from app.audit.recorder import Kind, configure, record, recorder
from app.audit.redaction import AuditLevel
from app.audit.sinks import AuditEvent, AuditSink, DatabaseSink, MemorySink, NullSink

__all__ = [
    "AuditEvent",
    "AuditLevel",
    "AuditSink",
    "DatabaseSink",
    "Kind",
    "MemorySink",
    "NullSink",
    "bind",
    "configure",
    "current",
    "record",
    "recorder",
]
