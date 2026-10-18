"""What a learner may do: limits by kind of learner and plan (TECH_SPEC D27).

Anonymous learners may make a few maps; an account gets more, with no other usage limits
for now. Tiers or pay-as-you-go credits aren't built yet. When one is chosen, it becomes
another `UsagePolicy` (reading the learner's plan, or a credit ledger) without the use cases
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
    limit: int | None  # None: unlimited
    reason: str = ""  # learner-facing, when not allowed


class UsagePolicy(Protocol):
    def may_create_curriculum(self, kind: LearnerKind, plan: str, existing: int) -> Limit: ...


@dataclass(frozen=True, slots=True)
class PlanLimits:
    anonymous_max: int = 2
    account_max: int = 20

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
