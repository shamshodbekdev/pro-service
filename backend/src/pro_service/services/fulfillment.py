"""After an approval: getting the product to the customer (ADR-0016).

* stock products are delivered inside the approval transaction (``CheckoutService``);
* Bitrefill products are bought here, after the commit, then polled to completion;
* manual products, and any failure, wait for an admin, who can retry, deliver by hand
  or refund.

Every outcome is reported to ``listeners`` (the Telegram notifier): delivered orders get
a new message with the code; failures put the order in ``needs_attention``, tell the
customer calmly that it is being prepared and alert admins with the reason.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Protocol

from sqlalchemy import select

from pro_service.core.exceptions import ConflictError, NotFoundError, ValidationError
from pro_service.core.logging import get_logger
from pro_service.db.base import utcnow
from pro_service.db.models import BitrefillPurchase, Order, Subscription
from pro_service.db.uow import UowFactory
from pro_service.delivery.base import Delivery
from pro_service.delivery.bitrefill.provider import BitrefillDeliveryProvider, PurchaseResult
from pro_service.delivery.stock.provider import StockDeliveryProvider
from pro_service.domain.enums import (
    DeliveryType,
    OrderStatus,
    PaymentStatus,
    PurchaseStatus,
    SubscriptionStatus,
)
from pro_service.services.checkout import CheckoutService, PaymentOutcome

log = get_logger(__name__)

Sleep = Callable[[float], Awaitable[None]]
QUICK_POLLS = (3, 5, 8, 12)  # seconds; afterwards the scheduler job takes over


class FulfilmentListener(Protocol):
    async def on_delivered(
        self, order: Order, delivery: Delivery, subscription: Subscription | None
    ) -> None: ...

    async def on_attention(
        self, order: Order, reason: str, detail: str | None, *, first: bool
    ) -> None: ...

    async def on_refunded(self, order: Order) -> None: ...


@dataclass
class FulfillmentService:
    uow: UowFactory
    checkout: CheckoutService
    bitrefill: BitrefillDeliveryProvider
    stock: StockDeliveryProvider
    clock: Callable[[], datetime] = utcnow
    sleep: Sleep = asyncio.sleep
    listeners: list[FulfilmentListener] = field(default_factory=list)
    _tasks: set[asyncio.Task[PurchaseResult]] = field(default_factory=set)

    # ------------------------------------------------------------------ after approval

    async def on_paid(self, outcome: PaymentOutcome) -> None:
        """Post-payment hook: start the Bitrefill purchase or report a stuck order."""
        if outcome.bitrefill:
            task = asyncio.create_task(self.run_bitrefill(outcome.order.id))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
        elif outcome.attention:
            for listener in self.listeners:
                await listener.on_attention(outcome.order, outcome.attention, None, first=True)

    async def wait_idle(self) -> None:
        """Tests and shutdown: wait for purchases started by :meth:`on_paid`."""
        while self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)

    async def run_bitrefill(self, order_id: int, *, force: bool = False) -> PurchaseResult:
        try:
            result = await self.bitrefill.purchase(order_id, force=force)
            for delay in QUICK_POLLS:
                if result.state != "waiting":
                    break
                await self.sleep(delay)
                result = await self.bitrefill.check(order_id)
            await self.apply(order_id, result)
            return result
        except Exception as exc:  # never lose an order silently
            log.exception("fulfilment.crashed", order_id=order_id)
            await self.mark_attention(order_id, "uncertain", type(exc).__name__)
            return PurchaseResult("uncertain", "uncertain", type(exc).__name__)

    async def poll_due(self) -> int:
        """Scheduler job: look at purchases Bitrefill is still working on."""
        now = self.clock()
        async with self.uow() as uow:
            due = await uow.purchases.due_polls(now)
        for order_id in due:
            await self.apply(order_id, await self.bitrefill.check(order_id))
        return len(due)

    async def recover_stale(self, *, older_than: timedelta = timedelta(minutes=10)) -> int:
        """A purchase stuck in «creating» means a crash mid-call: an admin must check."""
        cutoff = self.clock() - older_than
        stale: list[int] = []
        async with self.uow() as uow:
            rows = await uow.session.execute(
                select(BitrefillPurchase)
                .where(
                    BitrefillPurchase.status == PurchaseStatus.CREATING,
                    BitrefillPurchase.updated_at <= cutoff,
                )
                .with_for_update(skip_locked=True)
            )
            for purchase in rows.scalars():
                purchase.status = PurchaseStatus.UNCERTAIN
                stale.append(purchase.order_id)
            await uow.commit()
        for order_id in stale:
            await self.mark_attention(order_id, "uncertain", "interrupted purchase")
        return len(stale)

    async def apply(self, order_id: int, result: PurchaseResult) -> None:
        if result.state == "delivered" and result.text:
            await self._deliver(order_id, result.text, DeliveryType.BITREFILL)
        elif result.state in ("failed", "uncertain"):
            await self.mark_attention(order_id, result.reason or "failed", result.detail)

    async def _deliver(
        self,
        order_id: int,
        text: str,
        source: DeliveryType,
        *,
        admin_id: int | None = None,
        allowed: tuple[OrderStatus, ...] = (OrderStatus.DELIVERING, OrderStatus.NEEDS_ATTENTION),
    ) -> Order | None:
        now = self.clock()
        async with self.uow() as uow:
            order = await uow.orders.lock(order_id)
            if order is None or order.status not in allowed:
                return None
            product = await uow.products.get(order.product_id)
            assert product is not None
            delivery = Delivery(text, source)
            sub = await self.checkout.complete(uow, order, product, delivery, now)
            if admin_id is not None:
                uow.audit.record(admin_id, "order.deliver", "order", order.id, {"source": source})
            await uow.commit()
            order.product = product
        log.info("order.delivered", order_id=order_id, source=source.value)
        for listener in self.listeners:
            await listener.on_delivered(order, delivery, sub)
        return order

    async def mark_attention(self, order_id: int, reason: str, detail: str | None) -> None:
        async with self.uow() as uow:
            order = await uow.orders.lock(order_id)
            if order is None or order.status not in (
                OrderStatus.PAID,
                OrderStatus.DELIVERING,
                OrderStatus.NEEDS_ATTENTION,
            ):
                return
            first = order.status is not OrderStatus.NEEDS_ATTENTION
            order.status = OrderStatus.NEEDS_ATTENTION
            order.attention_reason = reason[:48]
            await uow.commit()
        log.warning("order.needs_attention", order_id=order_id, reason=reason)
        for listener in self.listeners:
            await listener.on_attention(order, reason, detail, first=first)

    # ------------------------------------------------------------------ admin actions

    async def retry(self, order_id: int, *, admin_id: int, force: bool = False) -> Order:
        """Try the automatic delivery again. Never buys twice: checks the purchase first."""
        async with self.uow() as uow:
            order = await uow.orders.lock(order_id)
            if order is None:
                raise NotFoundError()
            if order.status is not OrderStatus.NEEDS_ATTENTION:
                raise ConflictError("order_not_deliverable")
            product = await uow.products.get(order.product_id)
            assert product is not None
            kind = product.delivery_type
            if kind is DeliveryType.MANUAL:
                raise ConflictError("deliver_manually")
            if kind is DeliveryType.BITREFILL:
                purchase = await uow.purchases.for_order(order.id)
                if (
                    purchase is not None
                    and purchase.status in (PurchaseStatus.UNCERTAIN, PurchaseStatus.CREATING)
                    and not purchase.invoice_id
                    and not force
                ):
                    raise ConflictError("purchase_uncertain")
                order.status = OrderStatus.DELIVERING
                uow.audit.record(
                    admin_id, "order.retry", "order", order.id, {"force": force, "kind": kind}
                )
                await uow.commit()
            else:
                delivery = await self.stock.deliver(uow, order)
                if delivery is None:
                    raise ConflictError("out_of_stock")
                sub = await self.checkout.complete(uow, order, product, delivery, self.clock())
                uow.audit.record(admin_id, "order.retry", "order", order.id, {"kind": kind})
                await uow.commit()
                order.product = product
                for listener in self.listeners:
                    await listener.on_delivered(order, delivery, sub)
                return order
        await self.run_bitrefill(order_id, force=force)
        async with self.uow() as uow:
            fresh = await uow.orders.get(order_id)
        assert fresh is not None
        return fresh

    async def deliver_manually(self, order_id: int, text: str, *, admin_id: int) -> Order:
        """An admin typed what the customer gets (manual products, or after a failure)."""
        text = text.strip()
        if not text:
            raise ValidationError()
        order = await self._deliver(
            order_id,
            text,
            DeliveryType.MANUAL,
            admin_id=admin_id,
            allowed=(OrderStatus.PAID, OrderStatus.NEEDS_ATTENTION),
        )
        if order is None:
            raise ConflictError("order_not_deliverable")
        return order

    async def refund(self, order_id: int, *, admin_id: int, note: str | None) -> Order:
        """Record that the money went back to the customer (done outside the bot)."""
        async with self.uow() as uow:
            order = await uow.orders.lock(order_id)
            if order is None:
                raise NotFoundError()
            if order.status is OrderStatus.DELIVERING:
                raise ConflictError("delivery_in_progress")
            if not order.status.is_paid:
                raise ConflictError("order_not_refundable")
            now = self.clock()
            order.status = OrderStatus.REFUNDED
            order.refunded_at = now
            if note:
                order.admin_note = note.strip()[:1000] or order.admin_note
            sub = await uow.subscriptions.by_order(order.id)
            if sub is not None and sub.status is SubscriptionStatus.ACTIVE:
                sub.status = SubscriptionStatus.CANCELLED
                sub.auto_renew = False
            payment = await uow.payments.latest_for_order(order.id)
            if payment is not None and payment.status is PaymentStatus.SUCCEEDED:
                payment.status = PaymentStatus.REFUNDED
            uow.audit.record(admin_id, "order.refund", "order", order.id, {"note": note})
            await uow.commit()
        for listener in self.listeners:
            await listener.on_refunded(order)
        return order
