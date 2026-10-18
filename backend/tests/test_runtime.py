"""Settings an admin can change while the app runs (TECH_SPEC D38)."""

from contextlib import nullcontext
from datetime import UTC, datetime

import pytest

from app.config import ConfigError, get_settings
from app.models import AppSettingRow
from app.runtime import KNOBS, RuntimeSettings

NOW = datetime(2026, 10, 18, tzinfo=UTC)


class Ticks:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def runtime(session):
    clock = Ticks()
    return RuntimeSettings(get_settings(), clock), (lambda: nullcontext(session)), clock


def test_every_knob_is_a_real_setting():
    fields = set(type(get_settings()).model_fields)
    assert {knob.name for knob in KNOBS} <= fields


def test_overrides_apply_and_what_is_built_from_them_is_rebuilt(runtime):
    store, factory, _ = runtime
    assert store.current(factory).daily_budget_usd == get_settings().daily_budget_usd
    built = store.derived("thing", lambda s: object())
    assert store.derived("thing", lambda s: object()) is built  # unchanged: cached

    store.save(factory, {"daily_budget_usd": 3, "citations": False}, None, NOW)
    current = store.current(factory)
    assert (current.daily_budget_usd, current.citations) == (3.0, False)
    assert store.derived("thing", lambda s: object()) is not built  # rebuilt after a change

    store.save(factory, {"daily_budget_usd": None}, None, NOW)  # back to the .env value
    assert store.current(factory).daily_budget_usd == get_settings().daily_budget_usd


def test_other_processes_see_changes_within_seconds(runtime, session):
    store, factory, clock = runtime
    store.current(factory)
    session.add(AppSettingRow(key="invite_only", value=True, updated_at=NOW))  # another admin
    session.flush()
    assert store.current(factory).invite_only is False  # read a moment ago: still cached
    clock.now += 10
    assert store.current(factory).invite_only is True


@pytest.mark.parametrize(
    "change",
    [{"daily_budget_usd": "lots"}, {"model_profile": "cheap"}, {"database_url": "x"}],
)
def test_bad_or_unknown_changes_are_refused(runtime, change):
    store, factory, _ = runtime
    with pytest.raises(ConfigError):
        store.save(factory, change, None, NOW)


def test_secrets_under_another_key_are_ignored_not_fatal(runtime, session):
    from app.models import AppSecretRow
    from app.vault import Vault

    store, factory, _ = runtime
    other = Vault("a different SECRETS_KEY").encrypt("sk-test-0123456789abcdef")
    session.add(AppSecretRow(name="openai_api_key", ciphertext=other, hint="…cdef", updated_at=NOW))
    session.flush()
    assert store.current(factory).openai_api_key == get_settings().openai_api_key
    assert store.stored_secrets()["openai_api_key"].readable is False
