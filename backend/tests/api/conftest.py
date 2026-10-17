"""API tests run against a real Postgres test database, each test inside a rolled-back
transaction, with the fake tutor LLM and a controllable clock."""

from contextlib import nullcontext
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app import audit
from app.api.deps import get_clock, get_session_factory, get_tutor
from app.audit.llm import AuditedLLM
from app.config import get_settings
from app.db import get_session
from app.main import app
from app.models import Base
from app.tutor import Tutor
from app.tutor.fake_llm import FakeTutorLLM

TEST_DB = "app_test"


@pytest.fixture(scope="session")
def engine():
    url = make_url(get_settings().database_url)
    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        exists = conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": TEST_DB})
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{TEST_DB}"'))
    admin.dispose()

    engine = create_engine(url.set(database=TEST_DB))
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def session(engine):
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    yield session
    session.close()
    transaction.rollback()
    connection.close()


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        # Advance a little on every read so finish times are strictly ordered.
        self.now += timedelta(seconds=1)
        return self.now

    def advance(self, **kwargs) -> None:
        self.now += timedelta(**kwargs)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def llm() -> FakeTutorLLM:
    return FakeTutorLLM()


@pytest.fixture
def audit_events():
    sink = audit.MemorySink()
    audit.configure(sink, audit.AuditLevel.FULL)
    yield sink
    audit.configure(audit.NullSink(), audit.AuditLevel.OFF)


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
