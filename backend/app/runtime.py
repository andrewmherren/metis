"""Settings an admin can change while the app runs (TECH_SPEC D38).

`.env` holds infrastructure and the *starting* values; the admin dashboard overrides the
knobs listed in `KNOBS`, stored in `app_settings`, and the secrets in `app.vault.SECRETS`
(the model's API key, TECH_SPEC D42), stored encrypted in `app_secrets`. Each process
re-reads both at most every few seconds, and anything built from settings (policies,
tutors, limits) is rebuilt when they change: see `derived`.
"""

import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from pydantic import ValidationError
from sqlalchemy import select

from app import vault
from app.config import ConfigError, Settings
from app.llm.factory import tier_models
from app.llm.profiles import profile_assignment
from app.models import AppSecretRow, AppSettingRow

Kind = Literal["bool", "int", "float", "choice", "text"]


@dataclass(frozen=True, slots=True)
class Knob:
    name: str  # the Settings field (and env var, upper-cased)
    group: str
    label: str
    help: str
    kind: Kind
    choices: tuple[str, ...] = ()


KNOBS: tuple[Knob, ...] = (
    Knob(
        "invite_only",
        "Access",
        "Invite only",
        "Only invited, verified emails (and admins) can use the app.",
        "bool",
    ),
    Knob(
        "support_email",
        "Access",
        "Support email",
        "Shown when someone needs to reach you, such as a locked account. Empty: ADMIN_EMAIL.",
        "text",
    ),
    Knob(
        "anonymous_max_curricula",
        "Limits",
        "Maps without an account",
        "How many maps an anonymous learner may make.",
        "int",
    ),
    Knob(
        "account_max_curricula",
        "Limits",
        "Maps per account",
        "How many maps an account may have.",
        "int",
    ),
    Knob(
        "anonymous_daily_usd",
        "Limits",
        "Daily spend, anonymous ($)",
        "Model spend per anonymous learner per day.",
        "float",
    ),
    Knob(
        "account_daily_usd",
        "Limits",
        "Daily spend, account ($)",
        "Model spend per account per day.",
        "float",
    ),
    Knob(
        "daily_budget_usd",
        "Limits",
        "Daily budget, whole app ($)",
        "Past this, every model call is refused until midnight UTC.",
        "float",
    ),
    Knob(
        "anonymous_budget_usd",
        "Limits",
        "Daily budget, all anonymous learners ($)",
        "Past this, anonymous learners are asked to make an account; accounts keep working.",
        "float",
    ),
    Knob(
        "new_learners_per_address_per_day",
        "Limits",
        "New anonymous learners per address per day",
        "0 turns the limit off.",
        "int",
    ),
    Knob("model_calls_in_flight", "Limits", "Model requests at once", "Per learner.", "int"),
    Knob(
        "writes_per_minute_per_ip",
        "Limits",
        "Writes per minute per address",
        "0 turns the limit off.",
        "int",
    ),
    Knob(
        "llm_provider",
        "Models",
        "Provider",
        "Whose models teach. Add its API key under Model keys.",
        "choice",
        ("anthropic", "openai"),
    ),
    Knob(
        "smart_model",
        "Models",
        "Smart model",
        "Empty: the provider's default (required for openai).",
        "text",
    ),
    Knob(
        "fast_model",
        "Models",
        "Fast model",
        "Empty: the provider's default, else the smart model.",
        "text",
    ),
    Knob(
        "openai_reasoning_effort",
        "Models",
        "Send reasoning effort (OpenAI)",
        "Only for reasoning models; others refuse the parameter.",
        "bool",
    ),
    Knob(
        "llm_timeout_seconds",
        "Models",
        "Model call timeout (seconds)",
        "How long one model call may take before it's retried or fails.",
        "float",
    ),
    Knob(
        "research_timeout_seconds",
        "Models",
        "Web research timeout (seconds)",
        "How long the search behind a lesson's citations may take.",
        "float",
    ),
    Knob(
        "llm_max_retries",
        "Models",
        "Retries",
        "After a failed or timed-out model call.",
        "int",
    ),
    Knob(
        "model_profile",
        "Models",
        "Model profile",
        "Which model each task uses, unless someone has their own (app/llm/profiles.py).",
        "choice",
        ("mixed", "smart", "fast"),
    ),
    Knob(
        "citations",
        "Teaching",
        "Citations",
        "Write lessons from a web search and cite the sources.",
        "bool",
    ),
    Knob(
        "continuous_placement",
        "Teaching",
        "Continuous placement",
        "Revise placement after each lesson learned.",
        "bool",
    ),
    Knob(
        "verify_every_n_lessons",
        "Teaching",
        "Verify every N lessons",
        "How often a skipped idea is checked.",
        "int",
    ),
    Knob(
        "retrieve_every_n_lessons",
        "Teaching",
        "Early review every N lessons",
        "When no review is due, while the learning gauge is green (D73).",
        "int",
    ),
    Knob("max_check_follow_ups", "Teaching", "Follow-up questions", "Per check round.", "int"),
    Knob(
        "lesson_checks",
        "Teaching",
        "Lesson questions",
        "key_points: one question per key point the lesson lists (1-3), passed when each is "
        "understood. moving_average: rounds until the average score is high enough (D65).",
        "choice",
        ("key_points", "moving_average"),
    ),
    Knob(
        "max_probes",
        "Teaching",
        "Prerequisite questions",
        "Before teaching an idea the learner chose.",
        "int",
    ),
    Knob(
        "daily_study_minutes",
        "Teaching",
        "Daily study minutes",
        "The learning gauge's prior for a day's effort.",
        "int",
    ),
    Knob(
        "audit_retention_days",
        "Retention",
        "Audit trail (days)",
        "How long the activity log is kept.",
        "int",
    ),
    Knob("security_retention_days", "Retention", "Security log (days)", "", "int"),
    Knob(
        "anonymous_retention_days",
        "Retention",
        "Idle anonymous learners (days)",
        "Deleted with their maps after this long unseen.",
        "int",
    ),
)
KNOB_NAMES = frozenset(knob.name for knob in KNOBS)
REFRESH_SECONDS = 5.0


@dataclass(frozen=True, slots=True)
class StoredSecret:
    hint: str  # "…abcd"
    updated_at: datetime
    readable: bool  # False: encrypted under another SECRETS_KEY, so ignored


SessionFactory = Callable[[], Any]


class RuntimeSettings:
    """The current settings: `.env` plus the admin's overrides."""

    def __init__(self, base: Settings, clock: Callable[[], float] = time.monotonic) -> None:
        self._base = base
        self._clock = clock
        self._overrides: dict[str, Any] = {}
        self._secrets: dict[str, str] = {}
        self._stored: dict[str, StoredSecret] = {}
        self._settings = base
        self._loaded_at = float("-inf")
        self.version = 0  # bumps whenever the overrides change
        self._derived: dict[str, tuple[int, Any]] = {}

    def current(self, session_factory: SessionFactory) -> Settings:
        """The settings now, re-reading the overrides if they may be stale."""
        if self._clock() - self._loaded_at > REFRESH_SECONDS:
            with session_factory() as session:
                rows = session.scalars(select(AppSettingRow)).all()
                overrides = {r.key: r.value for r in rows if r.key in KNOB_NAMES}
                secret_rows = session.scalars(select(AppSecretRow)).all()
                session.commit()
            self._apply(overrides, self._decrypt(secret_rows))
        return self._settings

    @property
    def base(self) -> Settings:
        """The .env values, before any override."""
        return self._base

    def latest(self) -> Settings:
        """The settings as last read, without touching the database (for middleware)."""
        return self._settings

    def overrides(self) -> dict[str, Any]:
        return dict(self._overrides)

    def stored_secrets(self) -> dict[str, StoredSecret]:
        """What the dashboard holds, by name: never the values."""
        return dict(self._stored)

    def derived[T](self, name: str, build: Callable[[Settings], T]) -> T:
        """Something built from the settings, rebuilt only when they change."""
        cached = self._derived.get(name)
        if cached is None or cached[0] != self.version:
            cached = (self.version, build(self._settings))
            self._derived[name] = cached
        return cached[1]

    def save(
        self,
        session_factory: SessionFactory,
        changes: dict[str, Any],
        by: uuid.UUID | None,
        now: datetime,
    ) -> Settings:
        """Validate and store changes (None resets a knob to its .env value)."""
        unknown = set(changes) - KNOB_NAMES
        if unknown:
            raise ConfigError(f"Not adjustable here: {sorted(unknown)}")
        overrides = {**self._overrides, **changes}
        overrides = {k: v for k, v in overrides.items() if v is not None}
        settings = _validated(self._base, overrides, self._secrets)  # ConfigError if bad
        with session_factory() as session:
            for key, value in changes.items():
                row = session.get(AppSettingRow, key)
                if value is None:
                    if row is not None:
                        session.delete(row)
                    continue
                if row is None:
                    row = AppSettingRow(key=key)
                    session.add(row)
                row.value = getattr(settings, key)
                row.updated_at = now
                row.updated_by = by
            session.commit()
        self._apply({k: getattr(settings, k) for k in overrides}, self._secrets)
        return settings

    def save_secret(
        self,
        session_factory: SessionFactory,
        name: str,
        value: str | None,
        by: uuid.UUID | None,
        now: datetime,
    ) -> None:
        """Store a secret encrypted, or remove it (None) to fall back to .env (D42)."""
        if name not in vault.SECRET_NAMES:
            raise ConfigError(f"Not a secret the dashboard stores: {name}")
        with session_factory() as session:
            row = session.get(AppSecretRow, name)
            if value is None:
                if row is not None:
                    session.delete(row)
            else:
                value = vault.checked(name, value)
                if row is None:
                    row = AppSecretRow(name=name)
                    session.add(row)
                row.ciphertext = vault.Vault(self._base.vault_key).encrypt(value)
                row.hint = vault.hint(value)
                row.updated_at = now
                row.updated_by = by
            session.flush()
            secrets = self._decrypt(session.scalars(select(AppSecretRow)).all())
            session.commit()
        self._apply(self._overrides, secrets)

    def _decrypt(self, rows: Sequence[AppSecretRow]) -> dict[str, str]:
        """The stored secrets' values; notes which can be read, for the dashboard."""
        box = vault.Vault(self._base.vault_key) if rows else None
        values: dict[str, str] = {}
        stored: dict[str, StoredSecret] = {}
        for row in rows:
            if box is None or row.name not in vault.SECRET_NAMES:
                continue
            value = box.decrypt(row.ciphertext)
            stored[row.name] = StoredSecret(row.hint, row.updated_at, value is not None)
            if value is not None:
                values[row.name] = value
        self._stored = stored
        return values

    def _apply(self, overrides: dict[str, Any], secrets: dict[str, str]) -> None:
        self._loaded_at = self._clock()
        if overrides == self._overrides and secrets == self._secrets:
            return
        if overrides or secrets:
            self._settings = _validated(self._base, overrides, secrets)
        else:
            self._settings = self._base
        self._overrides, self._secrets = overrides, secrets
        self.version += 1


def _validated(
    base: Settings, overrides: dict[str, Any], secrets: dict[str, str] | None = None
) -> Settings:
    """`base` with the overrides and secrets, checked like settings from the environment."""
    try:
        merged = Settings.model_validate({**base.model_dump(), **overrides, **(secrets or {})})
    except ValidationError as exc:
        raise ConfigError(str(exc).splitlines()[0] + ": " + exc.errors()[0]["msg"]) from exc
    profile_assignment(merged.model_profile)  # the name exists
    if merged.llm_provider != "fake":
        tier_models(merged)  # the provider has models to use (OpenAI needs them named)
    return merged
