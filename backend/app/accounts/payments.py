"""Payments, behind an interface so the processor can be replaced (TECH_SPEC D27).

Nothing is sold yet, so the only implementation is `NoPayments`. The plan is Stripe (or
similar) with its hosted checkout: card details never touch this app, which keeps it out of
PCI scope. A provider turns a purchase into an entitlement change (a plan, or credits).
"""

import uuid
from dataclasses import dataclass
from typing import Protocol

from app.domain import PaymentsName


class PaymentsDisabled(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class Entitlement:
    learner_id: uuid.UUID
    plan: str | None = None  # a new plan, for tiers
    credits: int = 0  # credits added, for pay-as-you-go


class PaymentProvider(Protocol):
    def checkout_url(self, learner_id: uuid.UUID, product: str, return_url: str) -> str:
        """Where to send the learner to pay (the processor's hosted page)."""
        ...

    def handle_webhook(self, payload: bytes, signature: str) -> Entitlement | None:
        """Verify the processor's signed notice of a payment; what it entitles."""
        ...


class NoPayments:
    def checkout_url(self, learner_id: uuid.UUID, product: str, return_url: str) -> str:
        raise PaymentsDisabled("Payments aren't enabled")

    def handle_webhook(self, payload: bytes, signature: str) -> Entitlement | None:
        raise PaymentsDisabled("Payments aren't enabled")


def payment_provider(name: PaymentsName = "none") -> PaymentProvider:
    if name == "none":
        return NoPayments()
    raise ValueError(f"Unknown payment provider {name!r}")
