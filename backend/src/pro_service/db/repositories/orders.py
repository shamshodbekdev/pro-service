from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import func, select

from pro_service.db.models import Order, Payment
from pro_service.db.repositories.base import Repository
from pro_service.domain.enums import OrderStatus

PAID_STATUSES = (OrderStatus.PAID, OrderStatus.DELIVERED)


class OrderRepository(Repository[Order]):
    model = Order

    async def get_for_user(self, order_id: int, user_id: int) -> Order | None:
        stmt = select(Order).where(Order.id == order_id, Order.user_id == user_id)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def lock(self, order_id: int) -> Order | None:
        stmt = select(Order).where(Order.id == order_id).with_for_update(of=Order)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_for_user(
        self,
        user_id: int,
        *,
        statuses: Sequence[OrderStatus] | None = None,
        limit: int = 10,
        offset: int = 0,
    ) -> tuple[Sequence[Order], int]:
        stmt = select(Order).where(Order.user_id == user_id)
        if statuses:
            stmt = stmt.where(Order.status.in_(statuses))
        total = (
            await self.session.execute(select(func.count()).select_from(stmt.subquery()))
        ).scalar_one()
        rows = await self.session.execute(
            stmt.order_by(Order.id.desc()).limit(limit).offset(offset)
        )
        return rows.scalars().all(), int(total)

    async def pending_for_user_product(self, user_id: int, product_id: int) -> Sequence[Order]:
        stmt = (
            select(Order)
            .where(
                Order.user_id == user_id,
                Order.product_id == product_id,
                Order.status == OrderStatus.PENDING,
            )
            .with_for_update(of=Order)
        )
        return (await self.session.execute(stmt)).scalars().all()

    async def expired_pending_ids(self, now: datetime, limit: int = 200) -> list[int]:
        stmt = (
            select(Order.id)
            .where(Order.status == OrderStatus.PENDING, Order.expires_at <= now)
            .order_by(Order.id)
            .limit(limit)
        )
        return list((await self.session.execute(stmt)).scalars())

    async def user_stats(self, user_id: int) -> tuple[int, int]:
        """(number of paid orders, total spent in tiyin)."""
        stmt = select(func.count(), func.coalesce(func.sum(Order.total_tiyin), 0)).where(
            Order.user_id == user_id, Order.status.in_(PAID_STATUSES)
        )
        count, total = (await self.session.execute(stmt)).one()
        return int(count), int(total)

    async def has_paid_order(self, user_id: int) -> bool:
        stmt = select(Order.id).where(Order.user_id == user_id, Order.status.in_(PAID_STATUSES))
        return (await self.session.execute(stmt.limit(1))).first() is not None


class PaymentRepository(Repository[Payment]):
    model = Payment

    async def lock_by_external(self, provider: str, external_id: str) -> Payment | None:
        stmt = (
            select(Payment)
            .where(Payment.provider == provider, Payment.external_id == external_id)
            .with_for_update()
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_by_external(self, provider: str, external_id: str) -> Payment | None:
        stmt = select(Payment).where(
            Payment.provider == provider, Payment.external_id == external_id
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def latest_for_order(self, order_id: int) -> Payment | None:
        stmt = select(Payment).where(Payment.order_id == order_id).order_by(Payment.id.desc())
        return (await self.session.execute(stmt.limit(1))).scalar_one_or_none()
