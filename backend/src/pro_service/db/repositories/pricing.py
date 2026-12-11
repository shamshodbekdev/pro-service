"""Repositories for the pricing engine and HUMO automatic payments."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert

from pro_service.db.models import (
    ExchangeRate,
    HumoAccount,
    HumoTransaction,
    Order,
    PriceChange,
)
from pro_service.db.repositories.base import Repository
from pro_service.domain.enums import HumoTxStatus, OrderStatus, PayFlow


class RateRepository(Repository[ExchangeRate]):
    model = ExchangeRate

    async def all(self) -> Sequence[ExchangeRate]:
        return (await self.session.execute(select(ExchangeRate))).scalars().all()

    async def upsert(self, currency: str, rate: str, rate_date: str, now: datetime) -> None:
        stmt = insert(ExchangeRate).values(
            currency=currency, rate=rate, rate_date=rate_date, updated_at=now
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=[ExchangeRate.currency],
            set_={"rate": rate, "rate_date": rate_date, "updated_at": now},
        )
        await self.session.execute(stmt)


class PriceChangeRepository(Repository[PriceChange]):
    model = PriceChange

    async def for_product(self, product_id: int, *, limit: int = 50) -> Sequence[PriceChange]:
        stmt = (
            select(PriceChange)
            .where(PriceChange.product_id == product_id)
            .order_by(PriceChange.created_at.desc(), PriceChange.id.desc())
            .limit(limit)
        )
        return (await self.session.execute(stmt)).scalars().all()


class HumoAccountRepository(Repository[HumoAccount]):
    model = HumoAccount

    async def current(self, *, for_update: bool = False) -> HumoAccount | None:
        stmt = select(HumoAccount).order_by(HumoAccount.id).limit(1)
        if for_update:
            stmt = stmt.with_for_update()
        return (await self.session.execute(stmt)).scalar_one_or_none()


class HumoTxRepository(Repository[HumoTransaction]):
    model = HumoTransaction

    async def insert_new(self, values: dict[str, object]) -> int | None:
        """Store a transfer once; ``None`` if this notification was already stored."""
        stmt = (
            insert(HumoTransaction)
            .values(status=HumoTxStatus.NEW.value, **values)
            .on_conflict_do_nothing(index_elements=[HumoTransaction.dedup_key])
            .returning(HumoTransaction.id)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def lock(self, tx_id: int) -> HumoTransaction | None:
        stmt = select(HumoTransaction).where(HumoTransaction.id == tx_id).with_for_update()
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def new_ids(self, limit: int = 50) -> Sequence[int]:
        stmt = (
            select(HumoTransaction.id)
            .where(HumoTransaction.status == HumoTxStatus.NEW)
            .order_by(HumoTransaction.id)
            .limit(limit)
        )
        return (await self.session.execute(stmt)).scalars().all()

    async def paid_order(self, order_id: int) -> HumoTransaction | None:
        stmt = select(HumoTransaction).where(
            HumoTransaction.order_id == order_id,
            HumoTransaction.status.in_((HumoTxStatus.MATCHED, HumoTxStatus.ATTACHED)),
        )
        return (await self.session.execute(stmt.limit(1))).scalar_one_or_none()

    async def search(
        self,
        *,
        statuses: Sequence[HumoTxStatus] | None = None,
        q: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[Sequence[HumoTransaction], int]:
        stmt = select(HumoTransaction)
        if statuses:
            stmt = stmt.where(HumoTransaction.status.in_(statuses))
        if since is not None:
            stmt = stmt.where(HumoTransaction.created_at >= since)
        if until is not None:
            stmt = stmt.where(HumoTransaction.created_at < until)
        if q:
            term = q.strip().upper().removeprefix("BOT-")
            digits = "".join(ch for ch in term if ch.isdigit())
            conditions = [HumoTransaction.card_last4 == digits[-4:]] if len(digits) >= 4 else []
            if digits:
                conditions.append(HumoTransaction.order_id == int(digits))
                conditions.append(HumoTransaction.amount_tiyin == int(digits) * 100)
            if not conditions:
                return [], 0
            stmt = stmt.where(or_(*conditions))
        total = (
            await self.session.execute(select(func.count()).select_from(stmt.subquery()))
        ).scalar_one()
        rows = (
            (
                await self.session.execute(
                    stmt.order_by(HumoTransaction.created_at.desc(), HumoTransaction.id.desc())
                    .limit(limit)
                    .offset(offset)
                )
            )
            .scalars()
            .all()
        )
        return rows, total

    async def count(self, status: HumoTxStatus) -> int:
        stmt = select(func.count()).where(HumoTransaction.status == status)
        return (await self.session.execute(stmt)).scalar_one()

    async def last_at(self) -> datetime | None:
        stmt = select(func.max(HumoTransaction.created_at))
        return (await self.session.execute(stmt)).scalar_one()


async def open_auto_order(repo: Repository[Order], card_id: int, pay_tiyin: int) -> Order | None:
    """The order still waiting for exactly this transfer, locked."""
    stmt = (
        select(Order)
        .where(
            Order.auto_card_id == card_id,
            Order.pay_tiyin == pay_tiyin,
            Order.status.in_(
                (OrderStatus.AWAITING_PAYMENT, OrderStatus.PENDING_REVIEW, OrderStatus.REJECTED)
            ),
        )
        .with_for_update(of=Order)
    )
    return (await repo.session.execute(stmt)).unique().scalar_one_or_none()


async def recent_auto_orders(
    repo: Repository[Order], card_id: int, pay_tiyin: int, since: datetime
) -> Sequence[Order]:
    """Earlier automatic orders with this card and amount (expired, cancelled or paid)."""
    stmt = (
        select(Order)
        .where(
            Order.pay_flow == PayFlow.AUTO,
            Order.auto_card_id == card_id,
            Order.pay_tiyin == pay_tiyin,
            Order.created_at >= since,
        )
        .order_by(Order.created_at.desc())
        .limit(5)
    )
    return (await repo.session.execute(stmt)).unique().scalars().all()
