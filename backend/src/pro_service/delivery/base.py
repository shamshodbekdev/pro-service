"""Delivery provider contract: turns a paid order into something the customer can use."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from pro_service.db.models import Order
from pro_service.db.uow import UnitOfWork


@dataclass(frozen=True, slots=True)
class Delivery:
    credentials: str
    stock_item_id: int | None
    test_mode: bool


class DeliveryProvider(Protocol):
    async def deliver(self, uow: UnitOfWork, order: Order) -> Delivery | None:
        """Deliver inside the caller's transaction. ``None`` means manual delivery needed."""
