"""The audit trail and dev notes, end to end through the API (TECH_SPEC D20)."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import audit
from app.accounts import COOKIE, Learners
from app.audit.retention import purge_expired
from app.domain import AuditLevel
from app.llm import LLMError
from app.main import app
from app.models import AuditEventRow, LearnerRow

from .test_learning_flow import GOOD, create, lesson, reply, start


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


# --- the learner's level reaches every event (review B1, B2) ---


@pytest.fixture
def default_off(audit_events):
    """Like production: the recorder records nothing unless the learner's level says so."""
    audit.configure(audit_events, audit.AuditLevel.OFF)
    return audit_events


def test_request_events_follow_the_learners_level(client, full_audit, default_off):
    start(client)
    requests = default_off.of_kind("request")
    assert requests and requests[0].summary.startswith("POST /api/curricula")


def test_unexpected_errors_are_recorded_at_the_learners_level(
    client, full_audit, default_off, llm, monkeypatch
):
    cid = start(client)

    def broken(**kwargs):
        raise RuntimeError("bug")

    monkeypatch.setattr(llm, "generate", broken)
    quiet = TestClient(app, raise_server_exceptions=False, cookies=client.cookies)
    assert quiet.post(f"/api/curricula/{cid}/next").status_code == 500
    [error] = default_off.of_kind("error")
    assert error.data["error"] == "RuntimeError" and error.request_id is not None


def test_nothing_is_recorded_for_a_learner_who_chose_off(client, default_off):
    start(client)  # an anonymous learner: off by default
    assert default_off.events == []


def test_standard_detail_records_nothing_the_learner_typed(client, session, clock, default_off):
    """D27 promises "nothing you typed" at Standard (review S7): not in data, not in summaries."""
    learners = Learners(session, clock, None)
    principal, token = learners.create_anonymous()
    learners.update_settings(principal, audit_level=AuditLevel.STANDARD)
    client.cookies.set(COOKIE, token)

    typed = ["Zanzibar topic", "quokka answer", "narwhal question", "axolotl tangent"]
    cid = create(client, typed[0])
    client.post(f"/api/curricula/{cid}/approve", json={"branch_mode": "branch"})
    current = lesson(client, cid)
    reply(client, current["id"], f"a {typed[1]} that is long enough to count as a full answer")
    reply(client, current["id"], typed[2], mode="ask")
    client.post(f"/api/curricula/{cid}/questions", json={"question": typed[3]})
    assessment = client.post(f"/api/curricula/{cid}/assessment").json()
    client.post(f"/api/assessments/{assessment['id']}/reply", json={"message": typed[1]})
    client.post(f"/api/assessments/{assessment['id']}/finish")

    assert default_off.events  # it did record, at Standard
    recorded = json.dumps([(e.summary, e.data) for e in default_off.events]).lower()
    for text in typed:
        for word in text.lower().split()[:1]:  # the distinctive word
            assert word not in recorded, f"{word!r} reached the audit trail at Standard"
