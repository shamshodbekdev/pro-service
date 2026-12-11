from __future__ import annotations

from pro_service.db.models import Order
from pro_service.db.uow import UnitOfWork
from pro_service.delivery.base import Delivery
from pro_service.domain.enums import DeliveryType


class ManualDeliveryProvider:
    """Nothing to hand out automatically: the order waits in the admins' fulfilment queue."""

    kind = DeliveryType.MANUAL

    async def deliver(self, uow: UnitOfWork, order: Order) -> Delivery | None:
        return None
