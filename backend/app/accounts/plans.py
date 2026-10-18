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


class Plan(StrEnum):
    FREE = "free"  # every account today


@dataclass(frozen=True, slots=True)
class Limit:
    allowed: bool
    limit: float | None  # None: unlimited
    reason: str = ""  # learner-facing, when not allowed
    scope: str = "learner"  # whose limit: "learner", or "everyone" (the app's daily budget)


class UsagePolicy(Protocol):
    def may_create_curriculum(self, kind: LearnerKind, plan: str, existing: int) -> Limit: ...

    def may_call_model(
        self, kind: LearnerKind, plan: str, spent_today: float, everyone_today: float
    ) -> Limit:
        """Whether one more model call is allowed, given today's spend in dollars."""
        ...


@dataclass(frozen=True, slots=True)
class PlanLimits:
    anonymous_max: int = 2
    account_max: int = 20
    anonymous_daily_usd: float = 0.50
    account_daily_usd: float = 5.00
    daily_budget_usd: float = 20.00  # the whole app: the kill switch

    def may_call_model(
        self, kind: LearnerKind, plan: str, spent_today: float, everyone_today: float
    ) -> Limit:
        if everyone_today >= self.daily_budget_usd:
            return Limit(
                False,
                self.daily_budget_usd,
                "The tutor is resting for the day. Please come back tomorrow.",
                scope="everyone",
            )
        if kind is LearnerKind.ANONYMOUS:
            if spent_today < self.anonymous_daily_usd:
                return Limit(True, self.anonymous_daily_usd)
            return Limit(
                False,
                self.anonymous_daily_usd,
                "That's today's free tutoring without an account. Create a free account to "
                "keep going, or come back tomorrow.",
            )
        if spent_today < self.account_daily_usd:
            return Limit(True, self.account_daily_usd)
        return Limit(
            False,
            self.account_daily_usd,
            "That's today's tutoring for your account. It resets at midnight (UTC).",
        )

    def may_create_curriculum(self, kind: LearnerKind, plan: str, existing: int) -> Limit:
        if kind is LearnerKind.ANONYMOUS:
            if existing < self.anonymous_max:
                return Limit(True, self.anonymous_max)
            return Limit(
                False,
                self.anonymous_max,
                f"You've made {self.anonymous_max} maps without an account. Create a free "
                "account to make more, and to keep your progress on any device.",
            )
        if existing < self.account_max:
            return Limit(True, self.account_max)
        return Limit(
            False,
            self.account_max,
            f"You've reached the limit of {self.account_max} maps. Delete one to make room.",
        )
