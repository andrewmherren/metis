"""API tests: the HTTP app over the shared fixtures in tests/conftest.py."""

from contextlib import nullcontext

import pytest
from fastapi.testclient import TestClient

from app.accounts import COOKIE, Learners
from app.api.deps import get_clock, get_session_factory, get_tutor
from app.audit.llm import AuditedLLM
from app.db import get_session
from app.domain import AuditLevel
from app.main import app
from app.tutor import Tutor


@pytest.fixture
def client(session, clock, llm, audit_events):
    app.dependency_overrides[get_session] = lambda: session
    # The background generator shares the test session (and its rollback).
    app.dependency_overrides[get_session_factory] = lambda: lambda: nullcontext(session)
    app.dependency_overrides[get_clock] = lambda: clock
    # Audited like the real factory builds it (app.tutor.factory.build_tutor).
    tutor = Tutor(AuditedLLM(llm, "fake"), tutor_model="t", grader_model="g")
    app.dependency_overrides[get_tutor] = lambda: tutor
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def full_audit(client, session, clock):
    """Make the client an anonymous learner who chose full audit detail (TECH_SPEC D27):
    what's recorded is each learner's own setting, off by default."""
    learners = Learners(session, clock, None)
    principal, token = learners.create_anonymous()
    learners.update_settings(principal, audit_level=AuditLevel.FULL)
    client.cookies.set(COOKIE, token)
    return principal
