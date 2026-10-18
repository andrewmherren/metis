"""Shared test fixtures: a real Postgres test database (each test inside a rolled-back
transaction), the fake tutor LLM, a controllable clock, and an in-memory audit sink."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app import audit
from app.config import get_settings
from app.models import Base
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
