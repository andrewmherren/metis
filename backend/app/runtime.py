"""Settings an admin can change while the app runs (TECH_SPEC D38).

`.env` holds secrets, infrastructure and the *starting* values; the admin dashboard
overrides the knobs listed in `KNOBS`, stored in `app_settings`. Each process re-reads the
overrides at most every few seconds, and anything built from settings (policies, tutors,
limits) is rebuilt when they change: see `derived`.
"""

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from pydantic import ValidationError
from sqlalchemy import select

from app.config import ConfigError, Settings
from app.llm.profiles import profile_assignment
from app.models import AppSettingRow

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
    Knob("model_calls_in_flight", "Limits", "Model requests at once", "Per learner.", "int"),
    Knob(
        "writes_per_minute_per_ip",
        "Limits",
        "Writes per minute per address",
        "0 turns the limit off.",
        "int",
    ),
    Knob(
        "model_profile",
        "Models",
        "Model profile",
        "Which model each task uses, for everyone (app/llm/profiles.py).",
        "choice",
        ("mixed", "smart", "fast"),
    ),
    Knob(
        "model_profile_trial",
        "Models",
        "Profile trial",
        "A profile for a share of learners, e.g. fast:10. Empty: none.",
        "text",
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
        "Refresher every N lessons",
        "While the learning gauge is green.",
        "int",
    ),
    Knob("max_check_follow_ups", "Teaching", "Follow-up questions", "Per check round.", "int"),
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

SessionFactory = Callable[[], Any]


class RuntimeSettings:
    """The current settings: `.env` plus the admin's overrides."""

    def __init__(self, base: Settings, clock: Callable[[], float] = time.monotonic) -> None:
        self._base = base
        self._clock = clock
        self._overrides: dict[str, Any] = {}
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
                session.commit()
            self._apply(overrides)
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
        settings = _validated(self._base, overrides)  # raises ConfigError on a bad value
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
        self._apply({k: getattr(settings, k) for k in overrides})
        self._loaded_at = self._clock()
        return settings

    def _apply(self, overrides: dict[str, Any]) -> None:
        self._loaded_at = self._clock()
        if overrides == self._overrides:
            return
        self._settings = _validated(self._base, overrides) if overrides else self._base
        self._overrides = overrides
        self.version += 1


def _validated(base: Settings, overrides: dict[str, Any]) -> Settings:
    """`base` with the overrides, checked like settings from the environment are."""
    try:
        merged = Settings.model_validate({**base.model_dump(), **overrides})
    except ValidationError as exc:
        raise ConfigError(str(exc).splitlines()[0] + ": " + exc.errors()[0]["msg"]) from exc
    profile_assignment(merged.model_profile, merged.model_profile_trial)  # names exist
    return merged
