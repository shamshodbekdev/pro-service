"""Orders, manual card payments and delivery: the money path (ADR-0015, ADR-0016).

Every state change happens inside one database transaction with row locks:

* creating an order freezes the card to pay to and, for stock products, reserves a stock
  item (``FOR UPDATE SKIP LOCKED``), so an order that can be paid can be delivered;
* an **automatic** order (ADR-0018) gets a unique amount on a HUMO card: the total plus a
  random offset, unique per card among orders that can still be paid (partial unique
  index ``uq_orders_auto_amount``); the HUMO listener confirms it with
  :meth:`CheckoutService.confirm_transfer`;
* the customer's receipt moves the order to ``pending_review``;
* :meth:`CheckoutService.approve` confirms a receipt. It locks the order row, so when two
  admins press «Approve» at once exactly one wins and the other gets ``handled=False``
  with the id of the admin who acted.

Side effects that talk to the outside world (Telegram messages, the Bitrefill purchase)
run *after* the commit through ``post_payment_hooks``.
"""

from __future__ import annotations

import random
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.exc import IntegrityError

from pro_service.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    OrderExpiredError,
    OutOfStockError,
    ValidationError,
)
from pro_service.core.logging import get_logger
from pro_service.core.security import SecretBox
from pro_service.db.base import utcnow
from pro_service.db.models import Order, Payment, PaymentCard, Product, Receipt, Subscription
from pro_service.db.repositories.orders import open_counts_by_card
from pro_service.db.uow import UnitOfWork, UowFactory
from pro_service.delivery.base import Delivery, DeliveryProvider
from pro_service.domain.enums import (
    OPEN_STATUSES,
    PAID_STATUSES,
    DeliveryType,
    OrderStatus,
    PayFlow,
    PaymentMethod,
    PaymentStatus,
    ReceiptStatus,
    ReferralKind,
    StockStatus,
    SubscriptionStatus,
)
from pro_service.domain.values import Money, OrderId
from pro_service.services.catalog import Page
from pro_service.services.promo import quote_promo
from pro_service.services.referral import award_referral
from pro_service.services.settings import RuntimeSettings, SettingsService

log = get_logger(__name__)

Clock = Callable[[], datetime]
ListenerCheck = Callable[[], Awaitable[bool]]
MANUAL_PROVIDER = "manual"
HUMO_PROVIDER = "humo"
AMOUNT_ATTEMPTS = 5
REVIVABLE = (OrderStatus.EXPIRED, OrderStatus.CANCELLED)


async def _no_listener() -> bool:
    return False


@dataclass(slots=True)
class PaymentOutcome:
    """What an approval did; consumed by the notifier and the fulfilment service."""

    order: Order
    payment: Payment
    delivery: Delivery | None = None
    subscription: Subscription | None = None
    already_processed: bool = False
    referrer_id: int | None = None
    referrer_points: int = 0
    stock_left: int | None = None
    low_stock: bool = False
    needs_manual_delivery: bool = False
    bitrefill: bool = False  # the purchase runs after the commit
    attention: str | None = None  # delivery could not start: reason


@dataclass(slots=True)
class ReviewResult:
    """Result of an admin decision on a receipt. ``handled`` is False if someone was first."""

    order: Order
    receipt: Receipt | None
    handled: bool
    reviewer_id: int | None
    outcome: PaymentOutcome | None = None


@dataclass(frozen=True, slots=True)
class DeliveredOrder:
    order: Order
    delivery: Delivery
    subscription: Subscription | None


@dataclass(frozen=True, slots=True)
class ReceiptFile:
    kind: str  # photo | document
    file_id: str | None = None
    file_path: str | None = None
    file_name: str | None = None
    mime_type: str | None = None


PostPaymentHook = Callable[[PaymentOutcome], Awaitable[None]]


@dataclass(slots=True)
class HistoryFilter:
    statuses: Sequence[OrderStatus] | None = None

    @classmethod
    def named(cls, name: str | None) -> HistoryFilter:
        mapping: dict[str, Sequence[OrderStatus] | None] = {
            "all": None,
            "delivered": PAID_STATUSES,
            "pending": (*OPEN_STATUSES, OrderStatus.PENDING_REVIEW),
            "cancelled": (OrderStatus.CANCELLED, OrderStatus.EXPIRED, OrderStatus.REFUNDED),
        }
        return cls(mapping.get(name or "all"))


async def create_subscription(
    uow: UnitOfWork, order: Order, product: Product, now: datetime
) -> Subscription:
    """The subscription a delivered order grants (renewals extend the previous one)."""
    existing = await uow.subscriptions.by_order(order.id)
    if existing is not None:
        return existing
    starts_at = now
    auto_renew = order.auto_renew
    if order.renewal_of_id:
        previous = await uow.subscriptions.get(order.renewal_of_id, for_update=True)
        if previous is not None:
            if previous.status is SubscriptionStatus.ACTIVE and previous.expires_at > now:
                starts_at = previous.expires_at
            previous.renewed_by_order_id = order.id
            auto_renew = auto_renew or previous.auto_renew
            # The old subscription is superseded; reminders move to the new one.
            previous.reminded_1d = previous.reminded_3d = True
    sub = Subscription(
        user_id=order.user_id,
        product_id=product.id,
        order_id=order.id,
        status=SubscriptionStatus.ACTIVE,
        starts_at=starts_at,
        expires_at=starts_at + timedelta(days=product.duration_days),
        auto_renew=auto_renew,
    )
    uow.subscriptions.add(sub)
    await uow.flush()
    sub.product = product
    return sub


@dataclass
class CheckoutService:
    uow: UowFactory
    runtime: SettingsService
    providers: dict[DeliveryType, DeliveryProvider]
    box: SecretBox
    clock: Clock = utcnow
    post_payment_hooks: list[PostPaymentHook] = field(default_factory=list)
    listener_up: ListenerCheck = _no_listener
    rng: random.Random = field(default_factory=random.SystemRandom)

    # ------------------------------------------------------------------ payment routing

    async def flow_for_new_order(self, settings: RuntimeSettings) -> PayFlow:
        """Automatic when the HUMO listener runs; receipts as the fallback (ADR-0018)."""
        if settings.payment_mode == "manual":
            return PayFlow.RECEIPT
        if await self.listener_up():
            return PayFlow.AUTO
        if settings.listener_down_fallback:
            return PayFlow.RECEIPT
        raise ConflictError("payments_unavailable")

    async def receipts_allowed(self, order: Order) -> bool:
        """May the customer send a receipt for this order?"""
        if order.pay_flow is PayFlow.RECEIPT:
            return True
        settings = await self.runtime.get()
        if settings.payment_mode != "auto":
            return True
        return settings.listener_down_fallback and not await self.listener_up()

    # ------------------------------------------------------------------ orders

    async def create_order(
        self,
        user_id: int,
        product_id: int,
        *,
        promo_code: str | None = None,
        auto_renew: bool = False,
        renewal_of: int | None = None,
    ) -> Order:
        settings = await self.runtime.get()
        now = self.clock()
        async with self.uow() as uow:
            user = await uow.users.get(user_id)
            if user is None or not user.is_registered:
                raise ForbiddenError("not_registered")
            if user.is_banned:
                raise ForbiddenError("banned")
            product = await uow.products.get(product_id)
            if product is None or not product.is_active:
                raise NotFoundError("product_inactive")
            if not product.provider_available:
                raise ConflictError("product_unavailable")
            if renewal_of is not None:
                sub = await uow.subscriptions.get_for_user(renewal_of, user_id)
                if sub is None or sub.product_id != product_id:
                    raise NotFoundError()
                auto_renew = auto_renew or sub.auto_renew

            # One open order per user and product: replace the previous one. An order whose
            # receipt is under review is left alone (money may already have been sent).
            for previous in await uow.orders.open_for_user_product(user_id, product_id):
                await self._close(uow, previous, OrderStatus.CANCELLED, now)

            flow = await self.flow_for_new_order(settings)
            card, flow = await self._pick_card(uow, settings, now, flow)

            price = Money(product.price_tiyin)
            discount = Money.zero()
            promo_id = None
            if promo_code:
                quote = await quote_promo(uow, promo_code, product=product, user_id=user_id)
                discount, promo_id = quote.discount, quote.promo.id

            order = Order(
                user_id=user_id,
                product_id=product.id,
                promo_code_id=promo_id,
                renewal_of_id=renewal_of,
                price_tiyin=price.tiyin,
                discount_tiyin=discount.tiyin,
                total_tiyin=(price - discount).tiyin,
                status=OrderStatus.AWAITING_PAYMENT,
                payment_method=PaymentMethod.CARD,
                auto_renew=auto_renew and product.auto_renew_available,
                expires_at=now + timedelta(minutes=settings.order_expiry_minutes),
                product_name=dict(product.name),
                card_snapshot=card.snapshot(),
                pay_flow=flow,
                pay_tiyin=(price - discount).tiyin,
                auto_card_id=None,
            )
            if product.delivery_type is DeliveryType.BITREFILL:
                order.cost_amount = product.bitrefill_cost
                order.cost_currency = product.bitrefill_currency
            uow.orders.add(order)
            await uow.flush()
            if flow is PayFlow.AUTO:
                await self._assign_amount(uow, order, card.id, settings)
            if product.delivery_type is DeliveryType.STOCK and (
                await uow.stock.reserve(product.id, order.id) is None
            ):
                raise OutOfStockError()
            await uow.commit()
            order.product = product
            order.user = user
            log.info(
                "order.created",
                order_id=order.id,
                user_id=user_id,
                product_id=product_id,
                flow=flow.value,
            )
            return order

    async def _pick_card(
        self, uow: UnitOfWork, settings: RuntimeSettings, now: datetime, flow: PayFlow
    ) -> tuple[PaymentCard, PayFlow]:
        cards = list(await uow.cards.lock_active())
        if not cards:
            raise ConflictError("payments_unavailable")
        if flow is PayFlow.AUTO:
            auto = [c for c in cards if c.auto_enabled]
            if auto:
                cards = auto
            elif settings.listener_down_fallback:
                flow = PayFlow.RECEIPT  # no card is watched: receipts it is
            else:
                raise ConflictError("payments_unavailable")
        primary = next((c for c in cards if c.is_primary), cards[0])
        if settings.card_strategy == "round_robin" and len(cards) > 1:
            epoch = datetime.min.replace(tzinfo=now.tzinfo)
            card = min(cards, key=lambda c: (c.last_used_at or epoch, c.id))
        elif settings.card_strategy == "least_loaded" and len(cards) > 1:
            load = await open_counts_by_card(uow.session)
            card = min(cards, key=lambda c: (load.get(c.id, 0), not c.is_primary, c.id))
        else:
            card = primary
        card.last_used_at = now
        return card, flow

    async def _assign_amount(
        self,
        uow: UnitOfWork,
        order: Order,
        card_id: int,
        settings: RuntimeSettings,
        *,
        keep_offset: int | None = None,
    ) -> None:
        """Give the order an amount no other payable order on this card has.

        The candidates exclude amounts already taken; the partial unique index is the
        final guard against a race, and a conflict simply tries another offset.
        """
        low, high = settings.amount_offset_min, settings.amount_offset_max
        # Plain values: a rolled-back savepoint expires the ORM object.
        order_id, base = order.id, order.total_tiyin
        for attempt in range(AMOUNT_ATTEMPTS):
            taken = await uow.orders.open_auto_amounts(card_id, exclude=order_id)
            if keep_offset is not None and attempt == 0:
                offsets = [keep_offset]
            else:
                offsets = [o for o in range(low, high + 1) if base + o * 100 not in taken]
            if not offsets:
                raise ConflictError("payments_busy")
            offset = offsets[0] if len(offsets) == 1 else self.rng.choice(offsets)
            amount = base + offset * 100
            if amount in taken:
                continue
            try:
                async with uow.session.begin_nested():
                    order.auto_card_id = card_id
                    order.pay_tiyin = amount
                    await uow.flush()
            except IntegrityError:
                log.info("order.amount_conflict", order_id=order_id, attempt=attempt)
                await uow.session.refresh(order)
                continue
            return
        raise ConflictError("payments_busy")

    async def apply_promo(self, order_id: int, user_id: int, code: str | None) -> Order:
        """Apply (or with ``code=None`` remove) a promo code before the receipt is sent."""
        async with self.uow() as uow:
            order = await self._open_locked(uow, order_id, user_id)
            if order.status is not OrderStatus.AWAITING_PAYMENT:
                raise ConflictError("order_not_payable")
            product = await uow.products.get(order.product_id)
            assert product is not None
            price = Money(order.price_tiyin)
            if code:
                quote = await quote_promo(uow, code, product=product, user_id=user_id)
                order.promo_code_id = quote.promo.id
                order.discount_tiyin = quote.discount.tiyin
            else:
                order.promo_code_id = None
                order.discount_tiyin = 0
            offset = order.amount_due - order.total_tiyin
            order.total_tiyin = (price - Money(order.discount_tiyin)).tiyin
            if order.auto_card_id is not None and order.pay_flow is PayFlow.AUTO:
                settings = await self.runtime.get()
                await self._assign_amount(
                    uow, order, order.auto_card_id, settings, keep_offset=offset // 100
                )
            else:
                order.pay_tiyin = order.total_tiyin
            await uow.commit()
            return order

    async def set_auto_renew(self, order_id: int, user_id: int, enabled: bool) -> Order:
        async with self.uow() as uow:
            order = await self._open_locked(uow, order_id, user_id)
            order.auto_renew = enabled
            await uow.commit()
            return order

    async def cancel_order(self, order_id: int, user_id: int) -> Order:
        async with self.uow() as uow:
            order = await uow.orders.lock(order_id)
            if order is None or order.user_id != user_id:
                raise NotFoundError("order_not_found", order_id=str(OrderId(order_id)))
            if order.status is OrderStatus.PENDING_REVIEW:
                raise ConflictError("order_under_review")
            if order.status in OPEN_STATUSES:
                await self._close(uow, order, OrderStatus.CANCELLED, self.clock())
                await uow.commit()
            return order

    async def expire_due(self) -> list[Order]:
        """Close unpaid (or rejected) orders past their deadline and release their stock."""
        now = self.clock()
        expired: list[Order] = []
        async with self.uow() as uow:
            for order_id in await uow.orders.expired_open_ids(now):
                order = await uow.orders.lock(order_id)
                if order is not None and order.status in OPEN_STATUSES:
                    await self._close(uow, order, OrderStatus.EXPIRED, now)
                    expired.append(order)
            await uow.commit()
        return expired

    # ------------------------------------------------------------------ receipts

    async def submit_receipt(
        self, order_id: int, user_id: int, file: ReceiptFile
    ) -> tuple[Order, Receipt]:
        """The customer sent a payment receipt: the order waits for an admin."""
        if file.kind not in ("photo", "document"):
            raise ValidationError("receipt_invalid")
        async with self.uow() as uow:
            order = await self._open_locked(uow, order_id, user_id)
            if not await self.receipts_allowed(order):
                raise ConflictError("receipt_not_needed")
            receipt = Receipt(
                order_id=order.id,
                user_id=user_id,
                status=ReceiptStatus.PENDING,
                kind=file.kind,
                file_id=file.file_id,
                file_path=file.file_path,
                file_name=(file.file_name or "")[:128] or None,
                mime_type=(file.mime_type or "")[:64] or None,
                admin_messages=[],
            )
            uow.receipts.add(receipt)
            order.status = OrderStatus.PENDING_REVIEW
            order.reject_reason = None
            await uow.commit()
            receipt.order = order
            log.info("receipt.submitted", order_id=order.id, receipt_id=receipt.id)
            return order, receipt

    async def update_receipt(
        self,
        receipt_id: int,
        *,
        file_id: str | None = None,
        file_path: str | None = None,
        admin_messages: list[list[int]] | None = None,
    ) -> None:
        async with self.uow() as uow:
            receipt = await uow.receipts.get(receipt_id, for_update=True)
            if receipt is None:
                return
            if file_id and not receipt.file_id:
                receipt.file_id = file_id
            if file_path and not receipt.file_path:
                receipt.file_path = file_path
            if admin_messages is not None:
                receipt.admin_messages = [*receipt.admin_messages, *admin_messages]
            await uow.commit()

    async def receipt(self, receipt_id: int) -> Receipt:
        async with self.uow() as uow:
            receipt = await uow.receipts.get(receipt_id)
        if receipt is None:
            raise NotFoundError()
        return receipt

    async def approve(self, order_id: int, *, admin_id: int) -> ReviewResult:
        """Admin confirmed the money arrived. Idempotent; the first admin wins."""
        settings = await self.runtime.get()
        now = self.clock()
        async with self.uow() as uow:
            order = await uow.orders.lock(order_id)
            if order is None:
                raise NotFoundError()
            receipt = await uow.receipts.pending_for_order(order.id)
            if order.status is not OrderStatus.PENDING_REVIEW or receipt is None:
                latest = await uow.receipts.latest_for_order(order.id)
                return ReviewResult(order, latest, handled=False, reviewer_id=order.reviewed_by)

            receipt.status = ReceiptStatus.APPROVED
            receipt.reviewed_by = admin_id
            receipt.reviewed_at = now
            order.reviewed_by = admin_id
            order.reviewed_at = now
            payment = Payment(
                order_id=order.id,
                provider=MANUAL_PROVIDER,
                method=PaymentMethod.CARD,
                external_id=f"receipt-{receipt.id}",
                amount_tiyin=order.total_tiyin,
                status=PaymentStatus.SUCCEEDED,
                raw={"receipt_id": receipt.id, "card": order.card_snapshot, "by": admin_id},
                completed_at=now,
            )
            uow.payments.add(payment)
            outcome = await self._mark_paid(uow, order, payment, settings, now)
            uow.audit.record(
                admin_id, "payment.approve", "order", order.id, {"receipt": receipt.id}
            )
            await uow.commit()
            receipt.order = order

        log.info(
            "payment.approved",
            order_id=order.id,
            admin_id=admin_id,
            delivered=outcome.delivery is not None,
            bitrefill=outcome.bitrefill,
        )
        await self._run_hooks(outcome)
        return ReviewResult(order, receipt, handled=True, reviewer_id=admin_id, outcome=outcome)

    async def reject(self, order_id: int, reason: str, *, admin_id: int) -> ReviewResult:
        """The receipt does not prove a payment. The customer may send a new one."""
        reason = reason.strip()[:500]
        if not reason:
            raise ValidationError("reason_required")
        settings = await self.runtime.get()
        now = self.clock()
        async with self.uow() as uow:
            order = await uow.orders.lock(order_id)
            if order is None:
                raise NotFoundError()
            receipt = await uow.receipts.pending_for_order(order.id)
            if order.status is not OrderStatus.PENDING_REVIEW or receipt is None:
                latest = await uow.receipts.latest_for_order(order.id)
                return ReviewResult(order, latest, handled=False, reviewer_id=order.reviewed_by)
            receipt.status = ReceiptStatus.REJECTED
            receipt.reviewed_by = admin_id
            receipt.reviewed_at = now
            receipt.reject_reason = reason
            order.status = OrderStatus.REJECTED
            order.reject_reason = reason
            order.reviewed_by = admin_id
            order.reviewed_at = now
            # A fresh window to send a correct receipt (or to cancel).
            order.expires_at = now + timedelta(minutes=settings.order_expiry_minutes)
            uow.audit.record(admin_id, "payment.reject", "order", order.id, {"receipt": receipt.id})
            await uow.commit()
            receipt.order = order
        log.info("payment.rejected", order_id=order.id, admin_id=admin_id)
        return ReviewResult(order, receipt, handled=True, reviewer_id=admin_id)

    async def due_receipt_reminders(self) -> list[Receipt]:
        """Receipts waiting longer than the configured interval (marks them reminded)."""
        settings = await self.runtime.get()
        now = self.clock()
        before = now - timedelta(minutes=settings.receipt_reminder_minutes)
        async with self.uow() as uow:
            receipts = list(await uow.receipts.waiting_since(before))
            for receipt in receipts:
                receipt.reminded_at = now
            await uow.commit()
        return receipts

    # ------------------------------------------------------------------ automatic payments

    async def confirm_transfer(
        self,
        uow: UnitOfWork,
        order: Order,
        *,
        external_id: str,
        amount_tiyin: int,
        raw: dict[str, Any],
        settings: RuntimeSettings,
    ) -> PaymentOutcome:
        """A HUMO transfer pays ``order`` (locked by the caller, not paid yet).

        Also used when an admin attaches a transfer that arrived after the order expired:
        the order comes back and is delivered like any other (stock is reserved again).
        """
        now = self.clock()
        for receipt in await uow.receipts.for_order(order.id):
            if receipt.status is ReceiptStatus.PENDING:
                receipt.status = ReceiptStatus.SUPERSEDED
        order.reject_reason = None
        order.cancelled_at = None
        payment = Payment(
            order_id=order.id,
            provider=HUMO_PROVIDER,
            method=PaymentMethod.CARD,
            external_id=external_id,
            amount_tiyin=amount_tiyin,
            status=PaymentStatus.SUCCEEDED,
            raw=raw,
            completed_at=now,
        )
        uow.payments.add(payment)
        return await self._mark_paid(uow, order, payment, settings, now)

    async def after_payment(self, outcome: PaymentOutcome) -> None:
        """Run the post-payment hooks (notifications, Bitrefill) after the commit."""
        await self._run_hooks(outcome)

    # ------------------------------------------------------------------ paid core

    async def _mark_paid(
        self,
        uow: UnitOfWork,
        order: Order,
        payment: Payment,
        settings: RuntimeSettings,
        now: datetime,
    ) -> PaymentOutcome:
        """Order is paid: promo, referral, stats, then the product's delivery provider."""
        outcome = PaymentOutcome(order=order, payment=payment)
        order.status = OrderStatus.PAID
        order.paid_at = now
        order.payment_method = payment.method
        if order.promo_code_id:
            await uow.promo.redeem(order.promo_code_id, order.user_id, order.id)

        product = await uow.products.get(order.product_id, for_update=True)
        assert product is not None
        provider = self.providers[product.delivery_type]
        delivery = await provider.deliver(uow, order)
        if delivery is not None:
            outcome.subscription = await self.complete(uow, order, product, delivery, now)
            outcome.delivery = delivery
        elif product.delivery_type is DeliveryType.BITREFILL:
            order.status = OrderStatus.DELIVERING
            outcome.bitrefill = True
        elif product.delivery_type is DeliveryType.STOCK:
            order.status = OrderStatus.NEEDS_ATTENTION
            order.attention_reason = "out_of_stock"
            outcome.attention = "out_of_stock"
        else:
            outcome.needs_manual_delivery = True
        product.sold_count += 1

        user = await uow.users.get(order.user_id)
        if user is not None and user.referrer_id:
            points = settings.referral_points_purchase
            if await award_referral(
                uow,
                referrer_id=user.referrer_id,
                referee_id=user.id,
                kind=ReferralKind.PURCHASE,
                points=points,
                order_id=order.id,
            ):
                outcome.referrer_id, outcome.referrer_points = user.referrer_id, points

        if product.delivery_type is DeliveryType.STOCK:
            stock_left = (await uow.products.stock_counts([product.id])).get(product.id, 0)
            outcome.stock_left = stock_left
            outcome.low_stock = stock_left <= product.low_stock_threshold
        order.product = product
        if user is not None:
            order.user = user
        return outcome

    async def complete(
        self, uow: UnitOfWork, order: Order, product: Product, delivery: Delivery, now: datetime
    ) -> Subscription:
        """Store what the customer received (encrypted) and mark the order delivered."""
        order.delivery_enc = self.box.encrypt(delivery.credentials)
        order.status = OrderStatus.DELIVERED
        order.delivered_at = now
        order.attention_reason = None
        return await create_subscription(uow, order, product, now)

    async def _run_hooks(self, outcome: PaymentOutcome) -> None:
        for hook in self.post_payment_hooks:
            try:
                await hook(outcome)
            except Exception:
                log.exception("post_payment_hook.failed", order_id=outcome.order.id)

    async def remember_message(self, order_id: int, user_id: int, message_id: int) -> None:
        """Remember which chat message shows this order, so its buttons can be retired."""
        async with self.uow() as uow:
            order = await uow.orders.get_for_user(order_id, user_id)
            if order is not None and order.bot_message_id != message_id:
                order.bot_message_id = message_id
                await uow.commit()

    # ------------------------------------------------------------------ queries

    async def get_order(self, order_id: int, user_id: int) -> Order:
        async with self.uow() as uow:
            order = await uow.orders.get_for_user(order_id, user_id)
        if order is None:
            raise NotFoundError("order_not_found", order_id=str(OrderId(order_id)))
        return order

    async def find_order(self, raw: str, user_id: int) -> Order:
        return await self.get_order(OrderId.parse(raw).value, user_id)

    async def latest_receipt(self, order_id: int) -> Receipt | None:
        async with self.uow() as uow:
            return await uow.receipts.latest_for_order(order_id)

    async def history(
        self, user_id: int, *, status: str | None = None, page: int = 1, per_page: int = 6
    ) -> Page[Order]:
        page = max(1, page)
        async with self.uow() as uow:
            items, total = await uow.orders.list_for_user(
                user_id,
                statuses=HistoryFilter.named(status).statuses,
                limit=per_page,
                offset=(page - 1) * per_page,
            )
        return Page(list(items), total, page, per_page)

    async def delivered(self, order_id: int, user_id: int) -> DeliveredOrder:
        """Re-show a delivered order of the user: what was delivered and the subscription."""
        async with self.uow() as uow:
            order = await uow.orders.get_for_user(order_id, user_id)
            if order is None or order.status is not OrderStatus.DELIVERED:
                raise NotFoundError("order_not_found", order_id=str(OrderId(order_id)))
            sub = await uow.subscriptions.by_order(order.id)
            if order.delivery_enc:
                text = self.box.decrypt(order.delivery_enc)
                return DeliveredOrder(order, Delivery(text, order.product.delivery_type), sub)
            item = await uow.stock.reserved_for(order.id)
            if item is None or item.status is not StockStatus.SOLD:
                raise NotFoundError()
            return DeliveredOrder(
                order,
                Delivery(self.box.decrypt(item.payload_enc), DeliveryType.STOCK, item.id),
                sub,
            )

    # ------------------------------------------------------------------ internals

    async def _open_locked(self, uow: UnitOfWork, order_id: int, user_id: int) -> Order:
        """The user's order, locked, if it still accepts a receipt (expires it if late)."""
        order = await uow.orders.lock(order_id)
        if order is None or order.user_id != user_id:
            raise NotFoundError("order_not_found", order_id=str(OrderId(order_id)))
        if order.status in OPEN_STATUSES and order.expires_at <= self.clock():
            await self._close(uow, order, OrderStatus.EXPIRED, self.clock())
            await uow.commit()
            raise OrderExpiredError()
        if order.status is OrderStatus.EXPIRED:
            raise OrderExpiredError()
        if order.status is OrderStatus.PENDING_REVIEW:
            raise ConflictError("order_under_review")
        if not order.status.accepts_receipt:
            raise ConflictError("order_not_payable")
        return order

    @staticmethod
    async def _close(uow: UnitOfWork, order: Order, status: OrderStatus, now: datetime) -> None:
        order.status = status
        order.cancelled_at = now
        await uow.stock.release(order.id)
        for receipt in await uow.receipts.for_order(order.id):
            if receipt.status is ReceiptStatus.PENDING:
                receipt.status = ReceiptStatus.SUPERSEDED
