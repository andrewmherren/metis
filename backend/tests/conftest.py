"""Shared test fixtures: a real Postgres test database (each test inside a rolled-back
transaction), the fake tutor LLM, a controllable clock, and an in-memory audit sink."""

import os
from datetime import UTC, datetime, timedelta

# The backend container gets the developer's .env, so tests would otherwise run against
# whatever model it names (and fail on settings only that provider requires). Pin the
# model settings to the fake model before anything reads them: the same everywhere.
for _name in (
    "SMART_MODEL", "FAST_MODEL", "MODEL_PROFILE", "CITATIONS", "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_REASONING_EFFORT", "OLLAMA_BASE_URL",
    "FAKE_STREAM_DELAY", "LLM_TIMEOUT_SECONDS", "RESEARCH_TIMEOUT_SECONDS", "LLM_MAX_RETRIES",
):  # fmt: skip
    os.environ.pop(_name, None)
os.environ["LLM_PROVIDER"] = "fake"

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app import audit
from app.config import get_settings
from app.models import ADMIN_GROUP, Base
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
    with engine.begin() as conn:  # what the user-groups migration adds (D55)
        conn.execute(
            text(
                "INSERT INTO groups (id, name, builtin, created_at) "
                "VALUES (:id, 'Admin', true, now())"
            ),
            {"id": ADMIN_GROUP},
        )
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


@pytest.fixture(autouse=True)
def accounts_off_unless_a_test_says(monkeypatch):
    """Tests don't depend on the container's sign-in settings (compose turns Keycloak on)."""
    settings = get_settings()
    monkeypatch.setattr(settings, "auth_provider", "none")
    monkeypatch.setattr(settings, "oidc_issuer", "")
    monkeypatch.setattr(settings, "oidc_client_id", "")
    from app.api.deps import get_identity

    get_identity.cache_clear()
    yield
    get_identity.cache_clear()


@pytest.fixture(autouse=True)
def no_rate_limit_unless_a_test_says(monkeypatch):
    """Tests make many requests from one address; tests/api/test_limits.py checks the limit."""
    from app.accounts.learners import REJECTIONS
    from app.api.deps import get_runtime
    from app.main import _BAD_TOKENS

    monkeypatch.setattr(get_settings(), "writes_per_minute_per_ip", 0)
    monkeypatch.setattr(get_settings(), "new_learners_per_address_per_day", 0)
    get_runtime.cache_clear()  # fresh runtime settings (and limits built from them)
    REJECTIONS.reset()
    _BAD_TOKENS.reset()
    yield
    get_runtime.cache_clear()
