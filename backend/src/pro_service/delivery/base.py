"""Delivery provider contract: turns a paid order into something the customer can use.

Each product names its provider through ``Product.delivery_type`` (ADR-0016):

* ``stock``: hands out an encrypted stock item inside the payment transaction;
* ``bitrefill``: buys the item through the Bitrefill API *after* the transaction
  commits (network calls never run under row locks), then delivers asynchronously;
* ``manual``: an admin types the credentials.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from pro_service.db.models import Order
from pro_service.db.uow import UnitOfWork
from pro_service.domain.enums import DeliveryType


@dataclass(frozen=True, slots=True)
class Delivery:
    credentials: str
    source: DeliveryType
    stock_item_id: int | None = None


class DeliveryProvider(Protocol):
    kind: DeliveryType

    async def deliver(self, uow: UnitOfWork, order: Order) -> Delivery | None:
        """Deliver inside the caller's transaction.

        ``None`` means "not delivered here": the order waits for an admin (manual), for
        stock, or for the provider's own asynchronous step (Bitrefill).
        """
