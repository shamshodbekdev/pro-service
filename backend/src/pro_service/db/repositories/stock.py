from __future__ import annotations

from sqlalchemy import select, update

from pro_service.db.models import StockItem
from pro_service.db.repositories.base import Repository
from pro_service.domain.enums import StockStatus


class StockRepository(Repository[StockItem]):
    model = StockItem

    async def reserve(self, product_id: int, order_id: int) -> StockItem | None:
        """Atomically reserve one available item for an order.

        ``FOR UPDATE SKIP LOCKED`` lets concurrent transactions pick *different* rows
        instead of waiting on (or double-selling) the same one.
        """
        stmt = (
            select(StockItem)
            .where(StockItem.product_id == product_id, StockItem.status == StockStatus.AVAILABLE)
            .order_by(StockItem.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        item = (await self.session.execute(stmt)).scalar_one_or_none()
        if item is None:
            return None
        item.status = StockStatus.RESERVED
        item.order_id = order_id
        await self.session.flush()
        return item

    async def reserved_for(self, order_id: int) -> StockItem | None:
        stmt = select(StockItem).where(StockItem.order_id == order_id).with_for_update()
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def release(self, order_id: int) -> None:
        await self.session.execute(
            update(StockItem)
            .where(StockItem.order_id == order_id, StockItem.status == StockStatus.RESERVED)
            .values(status=StockStatus.AVAILABLE, order_id=None)
        )
