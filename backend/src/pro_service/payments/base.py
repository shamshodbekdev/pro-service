"""Payment provider contract.

Stage 1 uses :class:`~pro_service.payments.demo.provider.DemoPaymentProvider`.
Stage 2 implements the same protocol for Payme and Click and flips ``PAYMENT_MODE``.
Providers never touch the database: they translate between our orders and the
provider's API. The confirmation flow itself lives in ``services.checkout`` and is
identical for every provider (demo confirm = real webhook).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from pro_service.domain.enums import PaymentMethod


@dataclass(frozen=True, slots=True)
class PaymentRequest:
    order_id: int
    public_order_id: str
    amount_tiyin: int
    method: PaymentMethod
    user_id: int
    description: str


@dataclass(frozen=True, slots=True)
class PaymentIntent:
    external_id: str
    pay_url: str
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class PaymentEvent:
    """Normalised provider callback: what our checkout flow needs to know."""

    provider: str
    external_id: str
    amount_tiyin: int
    succeeded: bool
    raw: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class PaymentProvider(Protocol):
    name: str
    is_test: bool

    async def create_payment(self, request: PaymentRequest) -> PaymentIntent:
        """Register a payment with the provider and return where to send the user."""

    async def refund(self, external_id: str, amount_tiyin: int) -> None:
        """Return money to the customer (may be a no-op for providers without refunds)."""
