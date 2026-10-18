"""The audit trail and dev notes, end to end through the API (TECH_SPEC D20)."""

from datetime import UTC, datetime, timedelta

from app.audit.retention import purge_expired
from app.config import get_settings
from app.llm import LLMError
from app.models import AuditEventRow

from .test_learning_flow import GOOD, lesson, reply, start


def kinds(events):
    return [e.kind for e in events]


def test_generation_decisions_llm_calls_and_results_are_recorded(client, full_audit, audit_events):
    cid = start(client)
    current = lesson(client, cid)
    reply(client, current["id"], GOOD)

    recorded = kinds(audit_events.events)
    for kind in ("generation", "llm_call", "decision", "result", "request"):
        assert kind in recorded, kind

    [decision] = audit_events.of_kind("decision")
    assert decision.summary == "Next: foundations (new)"
    assert str(decision.lesson_id) == current["id"]
    assert decision.data["branch_mode"] == "branch"

    [result] = audit_events.of_kind("result")
    assert result.data["standing_changes"] == {"foundations": "new → learning"}
    assert result.data["round"][1]["text"] == GOOD  # full detail in development


def test_events_from_one_request_share_its_request_id(client, full_audit, audit_events):
    cid = start(client)
    response = client.post(f"/api/curricula/{cid}/next")
    request_id = response.headers["X-Request-ID"]
    tagged = {e.kind for e in audit_events.events if e.request_id == request_id}
    assert {"llm_call", "decision", "request"} <= tagged


def test_llm_failures_are_recorded_as_errors(client, full_audit, llm, audit_events, monkeypatch):
    cid = start(client)

    def broken(**kwargs):
        raise LLMError("upstream exploded")

    monkeypatch.setattr(llm, "generate", broken)
    client.post(f"/api/curricula/{cid}/next")
    [error] = audit_events.of_kind("error")
    assert error.summary.startswith("LLMError on POST")
    assert error.data["message"] == "upstream exploded"


def test_dev_note_is_saved_with_a_snapshot_of_the_moment(client, audit_events, monkeypatch):
    monkeypatch.setattr(get_settings(), "dev_notes_enabled", True)
    assert client.get("/api/config").json() == {"dev_notes_enabled": True, "auth": None}
    cid = start(client)
    current = lesson(client, cid)

    response = client.post(
        "/api/dev-notes",
        json={
            "text": "The follow-up question repeated itself\nsecond line",
            "page": f"/learn/{cid}",
            "curriculum_id": cid,
            "lesson_id": current["id"],
            "client": {"phase": "lesson"},
        },
    )
    assert response.status_code == 201
    [note] = audit_events.of_kind("dev_note")
    assert note.summary == "The follow-up question repeated itself"
    assert note.data["client"] == {"phase": "lesson"}
    assert note.data["snapshot"]["open_session"]["concept"] == "foundations"
    assert note.data["snapshot"]["concepts"]["foundations"] == "available"


def test_dev_notes_can_be_switched_off(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "dev_notes_enabled", False)
    assert client.get("/api/config").json() == {"dev_notes_enabled": False, "auth": None}
    response = client.post("/api/dev-notes", json={"text": "hi", "page": "/"})
    assert response.status_code == 404


def test_retention_purges_old_events_but_keeps_open_dev_notes(session):
    now = datetime(2026, 3, 1, tzinfo=UTC)
    old = now - timedelta(days=30)

    def event(kind, when, resolved=None):
        row = AuditEventRow(
            occurred_at=when, kind=kind, summary=kind, data={}, resolved_at=resolved
        )
        session.add(row)
        return row

    event("decision", old)
    event("dev_note", old)  # open: kept
    event("dev_note", old, resolved=now - timedelta(days=20))  # resolved: purged
    recent = event("decision", now - timedelta(days=1))
    session.flush()

    assert purge_expired(session, retention_days=14, now=now) == 2
    left = session.query(AuditEventRow).all()
    assert sorted((r.kind, r.resolved_at is None) for r in left) == [
        ("decision", True),
        ("dev_note", True),
    ]
    assert recent in left
