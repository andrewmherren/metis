"""Metering and daily spend caps for model calls (review S1, A5).

Every model call and web search is recorded per learner, with its tokens and cost, in
`model_usage`. Before each call, the learner's spend today and everyone's spend today are
checked against the `UsagePolicy`: past a learner's cap they're asked to come back tomorrow
(or make an account); past the whole app's budget every call is refused, a kill switch for
runaway cost. The usage table also feeds the usage report (python -m app.accounts.usage_report).

`MeteredLLM` and `MeteredResearcher` are decorators, like `AuditedLLM`: the tutor never
knows it's being metered.
"""

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import func, select

from app.accounts.plans import UsagePolicy
from app.accounts.security import SecurityKind, record_security
from app.audit.context import current
from app.domain import LearnerKind
from app.errors import AppError, ErrorCode
from app.llm.client import Effort, PartialCallback, StructuredLLM, T, Usage, UsageCallback
from app.llm.pricing import cost
from app.llm.research import Researcher, Source
from app.models import LearnerRow, ModelUsageRow

logger = logging.getLogger(__name__)


class SpendLimitReached(AppError):
    """No more model calls for this learner today, or for anyone (the code says which)."""


@dataclass(frozen=True, slots=True)
class Payer:
    """Whose budget a model call comes out of."""

    learner_id: uuid.UUID | None
    kind: LearnerKind
    plan: str
    profile: str  # the model profile in use (D32), so trials can be compared on cost


class UsageMeter:
    def __init__(
        self,
        session_factory: Callable[[], Any],
        policy: UsagePolicy,
        clock: Callable[[], datetime],
        provider: str,
    ) -> None:
        self._session_factory = session_factory
        self._policy = policy
        self._clock = clock
        self._provider = provider
        self._kill_switch_logged: datetime | None = None

    def check(self, payer: Payer) -> None:
        """Raise SpendLimitReached if this call would go over a cap."""
        today = _start_of_day(self._clock())
        with self._session_factory() as session:
            everyone = _spent(session, today, None)
            mine = _spent(session, today, payer.learner_id) if payer.learner_id else 0.0
            anonymous = (
                _spent_by_anonymous(session, today) if payer.kind is LearnerKind.ANONYMOUS else 0.0
            )
            limit = self._policy.may_call_model(payer.kind, payer.plan, mine, everyone, anonymous)
            if limit.allowed:
                return
            if limit.scope == "everyone":
                self._log_kill_switch(session, today, everyone)
        raise SpendLimitReached(limit.code or ErrorCode.SPEND_LIMIT_ACCOUNT)

    def record(self, payer: Payer, task: str, model: str, usage: Usage) -> None:
        """Write one call's usage. Never raises: metering mustn't break learning."""
        try:
            with self._session_factory() as session:
                session.add(
                    ModelUsageRow(
                        occurred_at=self._clock(),
                        learner_id=payer.learner_id,
                        curriculum_id=current().curriculum_id,
                        task=task,
                        provider=self._provider,
                        model=model,
                        profile=payer.profile,
                        input_tokens=usage.input_tokens,
                        output_tokens=usage.output_tokens,
                        web_searches=usage.web_searches,
                        cost_usd=cost(self._provider, model, usage),
                    )
                )
                session.commit()
        except Exception:
            logger.warning("Failed to record model usage", exc_info=True)

    def _log_kill_switch(self, session, today: datetime, spent: float) -> None:
        """Once a day in the security log, so the operator sees the app was switched off."""
        if self._kill_switch_logged == today:
            return
        self._kill_switch_logged = today
        logger.error("Daily model budget reached ($%.2f spent): model calls are refused", spent)
        record_security(
            session, SecurityKind.LIMIT_REACHED, None, self._clock(), scope="daily_budget"
        )
        session.commit()


def _start_of_day(now: datetime) -> datetime:
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def _spent(session, since: datetime, learner_id: uuid.UUID | None) -> float:
    query = select(func.coalesce(func.sum(ModelUsageRow.cost_usd), 0.0)).where(
        ModelUsageRow.occurred_at >= since
    )
    if learner_id is not None:
        query = query.where(ModelUsageRow.learner_id == learner_id)
    return float(session.scalar(query) or 0.0)


def _spent_by_anonymous(session, since: datetime) -> float:
    query = (
        select(func.coalesce(func.sum(ModelUsageRow.cost_usd), 0.0))
        .join(LearnerRow, LearnerRow.id == ModelUsageRow.learner_id)
        .where(
            ModelUsageRow.occurred_at >= since,
            LearnerRow.kind == LearnerKind.ANONYMOUS.value,
        )
    )
    return float(session.scalar(query) or 0.0)


class _Tally:
    def __init__(self, forward: UsageCallback | None) -> None:
        self._forward = forward
        self.usage: Usage | None = None

    def __call__(self, usage: Usage) -> None:
        self.usage = usage
        if self._forward is not None:
            self._forward(usage)


class MeteredLLM:
    """Checks the caps before each call and records what it used, even if it then failed."""

    def __init__(self, inner: StructuredLLM, meter: UsageMeter, payer: Payer) -> None:
        self._inner, self._meter, self._payer = inner, meter, payer

    def generate(
        self,
        *,
        system: str,
        prompt: str,
        output_type: type[T],
        model: str,
        effort: Effort,
        on_usage: UsageCallback | None = None,
    ) -> T:
        self._meter.check(self._payer)
        tally = _Tally(on_usage)
        try:
            return self._inner.generate(
                system=system,
                prompt=prompt,
                output_type=output_type,
                model=model,
                effort=effort,
                on_usage=tally,
            )
        finally:
            self._record(output_type.__name__, model, tally)

    def generate_streaming(
        self,
        *,
        system: str,
        prompt: str,
        output_type: type[T],
        model: str,
        effort: Effort,
        on_partial: PartialCallback,
        on_usage: UsageCallback | None = None,
    ) -> T:
        self._meter.check(self._payer)
        tally = _Tally(on_usage)
        try:
            return self._inner.generate_streaming(
                system=system,
                prompt=prompt,
                output_type=output_type,
                model=model,
                effort=effort,
                on_partial=on_partial,
                on_usage=tally,
            )
        finally:
            self._record(output_type.__name__, model, tally)

    def _record(self, task: str, model: str, tally: _Tally) -> None:
        if tally.usage is not None:
            self._meter.record(self._payer, task, model, tally.usage)


class MeteredResearcher:
    def __init__(self, inner: Researcher, meter: UsageMeter, payer: Payer) -> None:
        self._inner, self._meter, self._payer = inner, meter, payer

    def research(
        self, *, system: str, prompt: str, model: str, on_usage: UsageCallback | None = None
    ) -> list[Source]:
        self._meter.check(self._payer)
        tally = _Tally(on_usage)
        try:
            return self._inner.research(system=system, prompt=prompt, model=model, on_usage=tally)
        finally:
            if tally.usage is not None:
                self._meter.record(self._payer, "Research", model, tally.usage)


def spent_since(session, since: datetime) -> list[ModelUsageRow]:
    """Usage rows since a time, for the usage report."""
    query = select(ModelUsageRow).where(ModelUsageRow.occurred_at >= since)
    return list(session.scalars(query))


__all__ = [
    "MeteredLLM",
    "MeteredResearcher",
    "Payer",
    "SpendLimitReached",
    "UsageMeter",
    "spent_since",
]
