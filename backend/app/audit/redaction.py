"""How much detail the audit trail keeps. Production may hold user input it shouldn't store."""

from typing import Any

from app.domain import AuditLevel


def redact(sensitive: dict[str, Any], level: AuditLevel) -> dict[str, Any]:
    if level is AuditLevel.FULL:
        return dict(sensitive)
    return {key: _marker(value) for key, value in sensitive.items()}


def _marker(value: Any) -> str:
    size = len(value) if isinstance(value, str | list | dict) else 1
    return f"<redacted: {size} {'chars' if isinstance(value, str) else 'items'}>"
