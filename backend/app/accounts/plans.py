"""What a learner may do: limits by kind of learner and plan (TECH_SPEC D27).

Anonymous learners may make a few maps; an account gets more. Model calls are capped by
spend per learner per day, and by a daily budget for the whole app (review S1). Tiers or
pay-as-you-go credits aren't built yet. When one is chosen, it becomes another
`UsagePolicy` (reading the learner's plan, or a credit ledger) without the use cases
changing; payments arrive through `PaymentProvider` (app/accounts/payments.py).
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from app.domain import LearnerKind
from app.errors import ErrorCode


class Plan(StrEnum):
    FREE = "free"  # every account today


@dataclass(frozen=True, slots=True)
class Limit:
    allowed: bool
    limit: float | None  # None: unlimited
    code: ErrorCode | None = None  # why not, when not allowed (phrased in app/api/wording.py)
    scope: str = "learner"  # whose limit: "learner", or "everyone" (the app's daily budget)


class UsagePolicy(Protocol):
    def may_create_curriculum(self, kind: LearnerKind, plan: str, existing: int) -> Limit: ...

    def may_call_model(
        self,
        kind: LearnerKind,
        plan: str,
        spent_today: float,
        everyone_today: float,
        anonymous_today: float = 0.0,
    ) -> Limit:
        """Whether one more model call is allowed, given today's spend in dollars: this
        learner's, everyone's, and all anonymous learners' together."""
        ...


@dataclass(frozen=True, slots=True)
class PlanLimits:
    anonymous_max: int = 2
    account_max: int = 20
    anonymous_daily_usd: float = 0.50
    account_daily_usd: float = 5.00
    daily_budget_usd: float = 20.00  # the whole app: the kill switch
    # Anonymous learners together, so no one can make enough of them to use up the app's
    # budget and lock accounts out (review S20).
    anonymous_budget_usd: float = 5.00

    def may_call_model(
        self,
        kind: LearnerKind,
        plan: str,
        spent_today: float,
        everyone_today: float,
        anonymous_today: float = 0.0,
    ) -> Limit:
        if everyone_today >= self.daily_budget_usd:
            return Limit(
                False, self.daily_budget_usd, ErrorCode.DAILY_BUDGET_REACHED, scope="everyone"
            )
        if kind is LearnerKind.ANONYMOUS and anonymous_today >= self.anonymous_budget_usd:
            return Limit(
                False,
                self.anonymous_budget_usd,
                ErrorCode.ANONYMOUS_BUDGET_REACHED,
                scope="anonymous",
            )
        if kind is LearnerKind.ANONYMOUS:
            if spent_today < self.anonymous_daily_usd:
                return Limit(True, self.anonymous_daily_usd)
            return Limit(False, self.anonymous_daily_usd, ErrorCode.SPEND_LIMIT_ANONYMOUS)
        if spent_today < self.account_daily_usd:
            return Limit(True, self.account_daily_usd)
        return Limit(False, self.account_daily_usd, ErrorCode.SPEND_LIMIT_ACCOUNT)

    def may_create_curriculum(self, kind: LearnerKind, plan: str, existing: int) -> Limit:
        if kind is LearnerKind.ANONYMOUS:
            if existing < self.anonymous_max:
                return Limit(True, self.anonymous_max)
            return Limit(False, self.anonymous_max, ErrorCode.MAP_LIMIT_ANONYMOUS)
        if existing < self.account_max:
            return Limit(True, self.account_max)
        return Limit(False, self.account_max, ErrorCode.MAP_LIMIT_ACCOUNT)
