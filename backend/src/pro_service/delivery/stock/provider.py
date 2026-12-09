from __future__ import annotations

from pro_service.core.security import SecretBox
from pro_service.db.base import utcnow
from pro_service.db.models import Order
from pro_service.db.uow import UnitOfWork
from pro_service.delivery.base import Delivery
from pro_service.domain.enums import StockStatus


class StockDeliveryProvider:
    """Hands out the stock item reserved for the order (or reserves one now).

    Reservation uses ``SELECT … FOR UPDATE SKIP LOCKED`` (see ``StockRepository``) so
    concurrent buyers never receive the same item.
    """

    test_mode = False

    def __init__(self, box: SecretBox) -> None:
        self._box = box

    async def deliver(self, uow: UnitOfWork, order: Order) -> Delivery | None:
        item = await uow.stock.reserved_for(order.id)
        if item is None:
            item = await uow.stock.reserve(order.product_id, order.id)
        if item is None:
            return None
        item.status = StockStatus.SOLD
        item.sold_at = utcnow()
        return Delivery(
            credentials=self._box.decrypt(item.payload_enc),
            stock_item_id=item.id,
            test_mode=self.test_mode,
        )
