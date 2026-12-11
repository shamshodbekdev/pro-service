from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from pro_service.db.models import BitrefillPurchase, Order, Payment, PaymentCard, Receipt
from pro_service.db.repositories.base import Repository
from pro_service.domain.enums import (
    OPEN_STATUSES,
    PAID_STATUSES,
    OrderStatus,
    PurchaseStatus,
    ReceiptStatus,
)


class OrderRepository(Repository[Order]):
    model = Order

    async def open_auto_close_to(self, card_id: int, amount: int) -> Order | None:
        """A payable automatic order on this card whose price is ``amount`` without the
        unique tail, or whose exact amount is within 1 000 so'm (closest first)."""
        stmt = (
            select(Order)
            .where(
                Order.auto_card_id == card_id,
                Order.status.in_(
                    (OrderStatus.AWAITING_PAYMENT, OrderStatus.PENDING_REVIEW, OrderStatus.REJECTED)
                ),
                (Order.total_tiyin == amount) | (func.abs(Order.pay_tiyin - amount) <= 100_000),
            )
            .order_by(func.abs(Order.pay_tiyin - amount), Order.created_at.desc())
            .limit(1)
        )
        return (await self.session.execute(stmt)).unique().scalar_one_or_none()

    async def open_auto_amounts(self, card_id: int, *, exclude: int | None = None) -> set[int]:
        """Amounts on this card that payable automatic orders already use."""
        stmt = select(Order.pay_tiyin).where(
            Order.auto_card_id == card_id,
            Order.status.in_(
                (OrderStatus.AWAITING_PAYMENT, OrderStatus.PENDING_REVIEW, OrderStatus.REJECTED)
            ),
        )
        if exclude is not None:
            stmt = stmt.where(Order.id != exclude)
        return {int(v) for v in (await self.session.execute(stmt)).scalars().all() if v}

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

    async def open_for_user_product(self, user_id: int, product_id: int) -> Sequence[Order]:
        """Unpaid orders without a receipt under review (they can be replaced)."""
        stmt = (
            select(Order)
            .where(
                Order.user_id == user_id,
                Order.product_id == product_id,
                Order.status.in_(OPEN_STATUSES),
            )
            .with_for_update(of=Order)
        )
        return (await self.session.execute(stmt)).scalars().all()

    async def expired_open_ids(self, now: datetime, limit: int = 200) -> list[int]:
        stmt = (
            select(Order.id)
            .where(Order.status.in_(OPEN_STATUSES), Order.expires_at <= now)
            .order_by(Order.id)
            .limit(limit)
        )
        return list((await self.session.execute(stmt)).scalars())

    async def count_by_status(self, *statuses: OrderStatus) -> int:
        stmt = select(func.count()).select_from(Order).where(Order.status.in_(statuses))
        return int((await self.session.execute(stmt)).scalar_one())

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


class CardRepository(Repository[PaymentCard]):
    model = PaymentCard

    async def all(self) -> Sequence[PaymentCard]:
        stmt = select(PaymentCard).order_by(PaymentCard.is_primary.desc(), PaymentCard.id)
        return (await self.session.execute(stmt)).scalars().all()

    async def active(self) -> Sequence[PaymentCard]:
        stmt = (
            select(PaymentCard)
            .where(PaymentCard.is_active.is_(True))
            .order_by(PaymentCard.is_primary.desc(), PaymentCard.id)
        )
        return (await self.session.execute(stmt)).scalars().all()

    async def lock_active(self) -> Sequence[PaymentCard]:
        stmt = (
            select(PaymentCard)
            .where(PaymentCard.is_active.is_(True))
            .order_by(PaymentCard.id)
            .with_for_update()
        )
        return (await self.session.execute(stmt)).scalars().all()


class ReceiptRepository(Repository[Receipt]):
    model = Receipt

    async def pending_for_order(self, order_id: int) -> Receipt | None:
        stmt = (
            select(Receipt)
            .where(Receipt.order_id == order_id, Receipt.status == ReceiptStatus.PENDING)
            .order_by(Receipt.id.desc())
            .with_for_update(of=Receipt)
        )
        return (await self.session.execute(stmt.limit(1))).scalar_one_or_none()

    async def latest_for_order(self, order_id: int) -> Receipt | None:
        stmt = select(Receipt).where(Receipt.order_id == order_id).order_by(Receipt.id.desc())
        return (await self.session.execute(stmt.limit(1))).scalar_one_or_none()

    async def for_order(self, order_id: int) -> Sequence[Receipt]:
        stmt = select(Receipt).where(Receipt.order_id == order_id).order_by(Receipt.id)
        return (await self.session.execute(stmt)).scalars().all()

    async def waiting_since(self, before: datetime, *, limit: int = 50) -> Sequence[Receipt]:
        """Pending receipts not reviewed (or reminded about) since ``before``."""
        stmt = (
            select(Receipt)
            .where(
                Receipt.status == ReceiptStatus.PENDING,
                func.coalesce(Receipt.reminded_at, Receipt.created_at) <= before,
            )
            .order_by(Receipt.id)
            .limit(limit)
            .with_for_update(of=Receipt, skip_locked=True)
        )
        return (await self.session.execute(stmt)).scalars().all()


class PurchaseRepository(Repository[BitrefillPurchase]):
    model = BitrefillPurchase

    async def for_order(self, order_id: int, *, lock: bool = False) -> BitrefillPurchase | None:
        stmt = select(BitrefillPurchase).where(BitrefillPurchase.order_id == order_id)
        if lock:
            stmt = stmt.with_for_update()
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def due_polls(self, now: datetime, *, limit: int = 5) -> list[int]:
        stmt = (
            select(BitrefillPurchase.order_id)
            .where(
                BitrefillPurchase.status == PurchaseStatus.PENDING,
                BitrefillPurchase.next_poll_at <= now,
            )
            .order_by(BitrefillPurchase.next_poll_at)
            .limit(limit)
        )
        return list((await self.session.execute(stmt)).scalars())


async def open_counts_by_card(session: AsyncSession) -> dict[int, int]:
    """Unpaid automatic orders per card (for the «least loaded» card strategy)."""
    stmt = (
        select(Order.auto_card_id, func.count())
        .where(
            Order.auto_card_id.is_not(None),
            Order.status.in_(
                (OrderStatus.AWAITING_PAYMENT, OrderStatus.PENDING_REVIEW, OrderStatus.REJECTED)
            ),
        )
        .group_by(Order.auto_card_id)
    )
    return {int(cid): int(n) for cid, n in (await session.execute(stmt)).all() if cid is not None}
