"""The audit trail and dev notes, end to end through the API (TECH_SPEC D20)."""

from datetime import UTC, datetime, timedelta

from app.audit.retention import purge_expired
from app.llm import LLMError
from app.models import AuditEventRow, LearnerRow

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


def test_retention_purges_old_events(session):
    now = datetime(2026, 3, 1, tzinfo=UTC)

    def event(when):
        row = AuditEventRow(occurred_at=when, kind="decision", summary="d", data={})
        session.add(row)
        return row

    event(now - timedelta(days=30))
    recent = event(now - timedelta(days=1))
    session.flush()

    assert purge_expired(session, retention_days=14, now=now) == 1
    assert session.query(AuditEventRow).all() == [recent]


def test_a_learner_assigned_a_profile_gets_its_models(client, full_audit, session, audit_events):
    session.get(LearnerRow, full_audit.learner_id).model_profile = "fast"  # app.llm.assign
    session.commit()
    lesson(client, start(client))
    calls = audit_events.of_kind("llm_call")
    assert calls and {c.data["model"] for c in calls} == {"f"}  # the fast tier, everywhere
