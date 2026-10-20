"""Spend caps, the daily budget, one model request at a time, and the write limit
(review S1, S2, B5)."""

import uuid
from contextlib import nullcontext

import pytest

from app.accounts import PlanLimits
from app.accounts.usage import UsageMeter
from app.api.deps import get_runtime, get_settings, get_tutors
from app.api.limits import Busy, InFlight
from app.audit.llm import AuditedLLM
from app.llm.profiles import TierModels, profile_assignment
from app.main import app
from app.models import ModelUsageRow, SecurityEventRow
from app.tutor.factory import Tutors

from .test_learning_flow import GOOD, create, start


def metered(client, session, clock, llm, **caps):
    """The client, with model calls metered at real prices (the fake models are unknown,
    so they're charged at the dearest rate) and the given caps."""
    meter = UsageMeter(lambda: nullcontext(session), PlanLimits(**caps), lambda: clock.now, "test")
    tutors = Tutors(
        AuditedLLM(llm, "fake"), TierModels("s", "f"), profile_assignment("mixed"), meter=meter
    )
    app.dependency_overrides[get_tutors] = lambda: tutors
    return client


def test_every_model_call_is_recorded_with_its_learner_and_cost(client, session, clock, llm):
    cid = start(metered(client, session, clock, llm))
    client.post(f"/api/curricula/{cid}/next")
    rows = session.query(ModelUsageRow).all()
    assert {r.task for r in rows} >= {"GeneratedCurriculum", "Lesson"}
    assert all(r.learner_id is not None and r.cost_usd > 0 for r in rows)
    assert {r.profile for r in rows} == {"mixed"}


def test_an_anonymous_learner_past_todays_cap_is_asked_to_come_back(client, session, clock, llm):
    cid = start(metered(client, session, clock, llm, anonymous_daily_usd=0.000001))
    response = client.post(f"/api/curricula/{cid}/next")  # the map already spent the cap
    assert response.status_code == 429
    assert "Create a free account" in response.json()["detail"]

    clock.advance(days=1)  # a new day, a new allowance
    assert client.post(f"/api/curricula/{cid}/next").status_code == 200


def test_past_the_daily_budget_nobody_can_call_the_model(client, session, clock, llm):
    cid = start(metered(client, session, clock, llm, daily_budget_usd=0.000001))
    for _ in range(2):
        assert client.post(f"/api/curricula/{cid}/next").status_code == 429
    logged = session.query(SecurityEventRow).filter_by(kind="limit_reached").all()
    assert [e.details.get("scope") for e in logged].count("daily_budget") == 1  # once a day


def test_a_learner_runs_one_model_request_at_a_time():
    in_flight, learner = InFlight(per_learner=1), uuid.uuid4()
    with in_flight.hold(learner), pytest.raises(Busy), in_flight.hold(learner):
        pass
    with in_flight.hold(learner):
        pass  # released after the first finished
    with in_flight.hold(None), in_flight.hold(None):
        pass  # a visitor makes no model calls: not counted


def test_the_turn_is_given_back_before_background_work_runs(client, monkeypatch):
    """Passing a lesson starts a reassessment in the background; "Next lesson" mustn't
    wait for it (feedback: "still working on your last request")."""
    from app.api.deps import get_in_flight
    from app.learning.jobs import JobKind, JobRunner

    in_flight = InFlight(per_learner=1)
    app.dependency_overrides[get_in_flight] = lambda: in_flight
    held_during_job: list[bool] = []
    original = JobRunner.run

    def run(self, job):
        if job.kind is JobKind.REASSESS:
            held_during_job.append(sum(in_flight._running.values()) > 0)
        return original(self, job)

    monkeypatch.setattr(JobRunner, "run", run)
    cid = start(client)
    lesson = client.post(f"/api/curricula/{cid}/next").json()["lesson"]
    for _ in range(2):  # two strong answers pass it (the fake lesson's two key points)
        client.post(f"/api/lessons/{lesson['id']}/reply", json={"message": GOOD})
    assert held_during_job and not any(held_during_job)


def test_writes_per_address_are_limited_but_reads_are_not(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "writes_per_minute_per_ip", 2)
    get_runtime.cache_clear()
    for _ in range(2):
        create(client)
    assert client.post("/api/curricula", json={"topic": "one too many"}).status_code == 429
    assert client.get("/api/curricula").status_code == 200


def test_behind_cloudfront_each_viewer_has_their_own_limit(client, monkeypatch):
    """Every connection comes from CloudFront; the viewer's address is in a header (D41)."""
    monkeypatch.setattr(get_settings(), "writes_per_minute_per_ip", 1)
    monkeypatch.setattr(get_settings(), "client_address_from", "cloudfront")
    get_runtime.cache_clear()
    one = {"CloudFront-Viewer-Address": "198.51.100.7:51000"}
    other = {"CloudFront-Viewer-Address": "2001:db8::7:51001"}
    topic = {"topic": "Knots"}
    assert client.post("/api/curricula", json=topic, headers=one).status_code == 202
    assert client.post("/api/curricula", json=topic, headers=one).status_code == 429
    assert client.post("/api/curricula", json=topic, headers=other).status_code == 202


def test_oversized_bodies_are_refused_before_anything_reads_them(client):
    huge = {"topic": "x" * (70 * 1024)}
    assert client.post("/api/curricula", json=huge).status_code == 413


def test_feedback_context_is_typed_and_capped(client):
    note = {"text": "hi", "page": "/", "client": {"phase": "lesson", "made_up": "x" * 50}}
    assert client.post("/api/feedback", json=note).status_code == 201  # unknown keys dropped
    note["client"] = {"lastAction": "x" * 1000}
    assert client.post("/api/feedback", json=note).status_code == 422


def test_api_responses_carry_security_headers(client):
    headers = client.get("/api/health").headers
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    assert "Strict-Transport-Security" not in headers  # only over HTTPS


def test_production_refuses_unsafe_settings():
    from pydantic import SecretStr, ValidationError

    from app.config import Settings

    base = {
        "app_name": "T",
        "environment": "prod",
        "llm_provider": "anthropic",
        "writes_per_minute_per_ip": 30,
    }
    with pytest.raises(ValidationError, match="AUTH_PROVIDER=none") as refused:
        Settings(**base, auth_provider="none", cookie_secure=False, allowed_hosts="*")
    assert "COOKIE_SECURE" in str(refused.value) and "ALLOWED_HOSTS" in str(refused.value)
    assert "SECRETS_KEY" in str(refused.value)  # dashboard secrets need a real key (D42)
    assert "APP_URL isn't https" in str(refused.value)  # every address is https (S18)

    https = {
        "app_url": "https://tutor.example.com",
        "oidc_issuer": "https://cognito-idp.us-east-1.amazonaws.com/pool",
        "oidc_jwks_url": "",
        "smtp_host": "email-smtp.us-east-1.amazonaws.com",
        "smtp_starttls": True,
    }
    with pytest.raises(ValidationError, match="OPENAI_BASE_URL isn't https"):
        Settings(
            **base,
            **https,
            auth_provider="cognito",
            cookie_secure=True,
            allowed_hosts="api.example.com",
            secrets_key=SecretStr("a long random value"),
            openai_base_url="http://models.internal/v1",
        )
    safe = Settings(
        **base,
        **https,
        auth_provider="cognito",
        cookie_secure=True,
        allowed_hosts="api.example.com",
        secrets_key=SecretStr("a long random value"),
    )
    assert safe.is_prod and safe.hosts == ["api.example.com"]
