"""API tests: the HTTP app over the shared fixtures in tests/conftest.py."""

from contextlib import nullcontext

import pytest
from fastapi.testclient import TestClient

from app.accounts import COOKIE, Learners, OidcIdentityProvider
from app.accounts.email import RecordingEmailSender
from app.api.deps import (
    get_agreements,
    get_clock,
    get_identity,
    get_mailer,
    get_session_factory,
    get_tutors,
)
from app.audit.llm import AuditedLLM
from app.db import get_session
from app.domain import AuditLevel
from app.llm.profiles import TierModels, profile_assignment
from app.main import app
from app.tutor.factory import Tutors

from .identity import CLIENT, ISSUER, KEY


class AgreedToEverything:
    """Agreements, as if everyone had agreed to every document (D67)."""

    def needed(self, learner_id):
        return []

    def check(self, principal):
        return None


@pytest.fixture
def client(session, clock, llm, audit_events):
    app.dependency_overrides[get_session] = lambda: session
    # The background generator shares the test session (and its rollback).
    app.dependency_overrides[get_session_factory] = lambda: lambda: nullcontext(session)
    app.dependency_overrides[get_clock] = lambda: clock
    # Audited like the real factory builds it (app.tutor.factory.build_tutors).
    tutors = Tutors(AuditedLLM(llm, "fake"), TierModels("s", "f"), profile_assignment("mixed"))
    app.dependency_overrides[get_tutors] = lambda: tutors
    # Most tests aren't about the terms: everyone has agreed. test_legal.py uses the real gate.
    app.dependency_overrides[get_agreements] = lambda: AgreedToEverything()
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


@pytest.fixture
def accounts(client):
    """Accounts switched on, verifying tokens against the test key (Keycloak-style claims)."""
    provider = OidcIdentityProvider(ISSUER, CLIENT, "azp", keys=KEY.public_key())
    app.dependency_overrides[get_identity] = lambda: provider
    return client


@pytest.fixture
def mailbox():
    sent = RecordingEmailSender()
    app.dependency_overrides[get_mailer] = lambda: sent
    return sent
