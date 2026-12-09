"""Orders, payments and delivery: the money path.

Every state change happens inside one database transaction with row locks:

* creating an order reserves a stock item (``FOR UPDATE SKIP LOCKED``), so an order
  that can be paid can always be delivered;
* :meth:`CheckoutService.handle_payment_event` is the **single entry point** for paid
  orders. The demo "Confirm payment" button and the future Payme/Click webhooks both
  call it. It is idempotent per ``(provider, external_id)``.

Side effects that talk to the outside world (Telegram notifications) run *after* the
commit through ``post_payment_hooks``.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta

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
from pro_service.db.models import Order, Payment, Product, Subscription
from pro_service.db.uow import UnitOfWork, UowFactory
from pro_service.delivery.base import Delivery, DeliveryProvider
from pro_service.domain.enums import (
    OrderStatus,
    PaymentMethod,
    PaymentStatus,
    ReferralKind,
    StockStatus,
    SubscriptionStatus,
)
from pro_service.domain.values import Money, OrderId
from pro_service.payments.base import PaymentEvent, PaymentRequest
from pro_service.payments.registry import PaymentRegistry
from pro_service.services.catalog import Page
from pro_service.services.promo import quote_promo
from pro_service.services.referral import award_referral
from pro_service.services.settings import SettingsService

log = get_logger(__name__)

Clock = Callable[[], datetime]


@dataclass(slots=True)
class PaymentOutcome:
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


@dataclass(frozen=True, slots=True)
class DeliveredOrder:
    order: Order
    delivery: Delivery
    subscription: Subscription | None


PostPaymentHook = Callable[[PaymentOutcome], Awaitable[None]]


@dataclass(slots=True)
class HistoryFilter:
    statuses: Sequence[OrderStatus] | None = None

    @classmethod
    def named(cls, name: str | None) -> HistoryFilter:
        mapping: dict[str, Sequence[OrderStatus] | None] = {
            "all": None,
            "delivered": (OrderStatus.DELIVERED, OrderStatus.PAID),
            "pending": (OrderStatus.PENDING,),
            "cancelled": (OrderStatus.CANCELLED, OrderStatus.EXPIRED, OrderStatus.REFUNDED),
        }
        return cls(mapping.get(name or "all"))


@dataclass
class CheckoutService:
    uow: UowFactory
    runtime: SettingsService
    payments: PaymentRegistry
    delivery: DeliveryProvider
    box: SecretBox
    clock: Clock = utcnow
    post_payment_hooks: list[PostPaymentHook] = field(default_factory=list)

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
            if renewal_of is not None:
                sub = await uow.subscriptions.get_for_user(renewal_of, user_id)
                if sub is None or sub.product_id != product_id:
                    raise NotFoundError()
                auto_renew = auto_renew or sub.auto_renew

            # One open order per user and product: replace the previous one.
            for previous in await uow.orders.pending_for_user_product(user_id, product_id):
                await self._close(uow, previous, OrderStatus.CANCELLED, now)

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
                status=OrderStatus.PENDING,
                auto_renew=auto_renew and product.auto_renew_available,
                expires_at=now + timedelta(minutes=settings.order_expiry_minutes),
                product_name=dict(product.name),
            )
            uow.orders.add(order)
            await uow.flush()
            if await uow.stock.reserve(product.id, order.id) is None:
                raise OutOfStockError()
            await uow.commit()
            order.product = product
            order.user = user
            log.info("order.created", order_id=order.id, user_id=user_id, product_id=product_id)
            return order

    async def apply_promo(self, order_id: int, user_id: int, code: str | None) -> Order:
        """Apply (or with ``code=None`` remove) a promo code on a pending order."""
        async with self.uow() as uow:
            order = await self._pending_locked(uow, order_id, user_id)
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
            order.total_tiyin = (price - Money(order.discount_tiyin)).tiyin
            await uow.commit()
            return order

    async def set_auto_renew(self, order_id: int, user_id: int, enabled: bool) -> Order:
        async with self.uow() as uow:
            order = await self._pending_locked(uow, order_id, user_id)
            order.auto_renew = enabled
            await uow.commit()
            return order

    async def cancel_order(self, order_id: int, user_id: int) -> Order:
        async with self.uow() as uow:
            order = await uow.orders.lock(order_id)
            if order is None or order.user_id != user_id:
                raise NotFoundError("order_not_found", order_id=str(OrderId(order_id)))
            if order.status is OrderStatus.PENDING:
                await self._close(uow, order, OrderStatus.CANCELLED, self.clock())
                await uow.commit()
            return order

    async def expire_due(self) -> list[Order]:
        """Expire unpaid orders past their deadline and release their stock (worker job)."""
        now = self.clock()
        expired: list[Order] = []
        async with self.uow() as uow:
            for order_id in await uow.orders.expired_pending_ids(now):
                order = await uow.orders.lock(order_id)
                if order is not None and order.status is OrderStatus.PENDING:
                    await self._close(uow, order, OrderStatus.EXPIRED, now)
                    expired.append(order)
            await uow.commit()
        return expired

    # ------------------------------------------------------------------ payments

    async def start_payment(self, order_id: int, user_id: int, method: PaymentMethod) -> Payment:
        settings = await self.runtime.get()
        if method not in settings.payment_methods:
            raise ValidationError("payment_method_disabled")
        provider = self.payments.provider_for(method, settings.payment_mode)
        async with self.uow() as uow:
            order = await self._pending_locked(uow, order_id, user_id)
            existing = await uow.payments.latest_for_order(order.id)
            if (
                existing is not None
                and existing.status is PaymentStatus.CREATED
                and existing.method is method
                and existing.amount_tiyin == order.total_tiyin
                and existing.provider == provider.name
            ):
                return existing
            intent = await provider.create_payment(
                PaymentRequest(
                    order_id=order.id,
                    public_order_id=order.public_id,
                    amount_tiyin=order.total_tiyin,
                    method=method,
                    user_id=user_id,
                    description=order.product_name.get("uz", ""),
                )
            )
            payment = Payment(
                order_id=order.id,
                provider=provider.name,
                method=method,
                external_id=intent.external_id,
                amount_tiyin=order.total_tiyin,
                status=PaymentStatus.CREATED,
                pay_url=intent.pay_url,
                raw=intent.raw,
            )
            uow.payments.add(payment)
            order.payment_method = method
            await uow.commit()
            return payment

    async def payment_for_user(self, external_id: str, user_id: int) -> tuple[Payment, Order]:
        async with self.uow() as uow:
            payment = await uow.payments.get_by_external("demo", external_id)
            if payment is None:
                raise NotFoundError()
            order = await uow.orders.get_for_user(payment.order_id, user_id)
            if order is None:
                raise NotFoundError()
            return payment, order

    async def demo_confirm(self, external_id: str, user_id: int) -> PaymentOutcome:
        """TEST MODE: behave exactly as if the provider had called our webhook.

        Like a real provider's pre-check (Payme ``CheckPerformTransaction``), an order
        that is no longer payable is rejected before any money would move.
        """
        payment, order = await self.payment_for_user(external_id, user_id)
        if payment.status is not PaymentStatus.SUCCEEDED:
            async with self.uow() as uow:
                await self._pending_locked(uow, order.id, user_id)
        return await self.handle_payment_event(
            PaymentEvent(
                provider=payment.provider,
                external_id=payment.external_id,
                amount_tiyin=payment.amount_tiyin,
                succeeded=True,
                raw={"demo": True, "confirmed_by": user_id},
            )
        )

    async def demo_cancel(self, external_id: str, user_id: int) -> Order:
        payment, order = await self.payment_for_user(external_id, user_id)
        async with self.uow() as uow:
            locked = await uow.payments.lock_by_external(payment.provider, payment.external_id)
            if locked is not None and locked.status is PaymentStatus.CREATED:
                locked.status = PaymentStatus.CANCELLED
                await uow.commit()
        return order

    async def handle_payment_event(self, event: PaymentEvent) -> PaymentOutcome:
        """Single, idempotent entry point for provider confirmations."""
        settings = await self.runtime.get()
        now = self.clock()
        async with self.uow() as uow:
            payment = await uow.payments.lock_by_external(event.provider, event.external_id)
            if payment is None:
                raise NotFoundError()
            order = await uow.orders.lock(payment.order_id)
            assert order is not None
            if payment.status is PaymentStatus.SUCCEEDED:
                return PaymentOutcome(order=order, payment=payment, already_processed=True)
            if not event.succeeded:
                payment.status = PaymentStatus.CANCELLED
                payment.raw = {**payment.raw, "event": event.raw}
                await uow.commit()
                return PaymentOutcome(order=order, payment=payment)
            if event.amount_tiyin != payment.amount_tiyin:
                raise ConflictError("payment_amount_mismatch")

            payment.status = PaymentStatus.SUCCEEDED
            payment.completed_at = now
            payment.raw = {**payment.raw, "event": event.raw}
            outcome = PaymentOutcome(order=order, payment=payment)

            if order.status in (OrderStatus.PAID, OrderStatus.DELIVERED):
                # A second successful payment for an already-paid order: needs a refund.
                log.warning("payment.duplicate", order_id=order.id, payment_id=payment.id)
                await uow.commit()
                outcome.already_processed = True
                return outcome

            late = order.status is not OrderStatus.PENDING
            order.status = OrderStatus.PAID
            order.paid_at = now
            order.payment_method = payment.method
            if late:
                log.warning("payment.late", order_id=order.id)

            if order.promo_code_id:
                await uow.promo.redeem(order.promo_code_id, order.user_id, order.id)

            delivery = await self.delivery.deliver(uow, order)
            product = await uow.products.get(order.product_id, for_update=True)
            assert product is not None
            if delivery is None:
                outcome.needs_manual_delivery = True
            else:
                outcome.delivery = delivery
                order.status = OrderStatus.DELIVERED
                order.delivered_at = now
                outcome.subscription = await self._subscribe(uow, order, product, now)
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

            stock_left = (await uow.products.stock_counts([product.id])).get(product.id, 0)
            outcome.stock_left = stock_left
            outcome.low_stock = stock_left <= product.low_stock_threshold
            await uow.commit()
            order.product = product
            if user is not None:
                order.user = user

        log.info(
            "payment.succeeded",
            order_id=order.id,
            provider=event.provider,
            delivered=outcome.delivery is not None,
        )
        for hook in self.post_payment_hooks:
            try:
                await hook(outcome)
            except Exception:
                log.exception("post_payment_hook.failed", order_id=order.id)
        return outcome

    async def remember_message(self, order_id: int, user_id: int, message_id: int) -> None:
        """Remember which chat message shows this order, so it can be updated when paid."""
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
        """Re-show a delivered order of the user: credentials and subscription."""
        async with self.uow() as uow:
            order = await uow.orders.get_for_user(order_id, user_id)
            if order is None or order.status is not OrderStatus.DELIVERED:
                raise NotFoundError("order_not_found", order_id=str(OrderId(order_id)))
            item = await uow.stock.reserved_for(order.id)
            if item is None or item.status is not StockStatus.SOLD:
                raise NotFoundError()
            sub = await uow.subscriptions.by_order(order.id)
            payment = await uow.payments.latest_for_order(order.id)
            test_mode = payment is None or self.payments.by_name(payment.provider).is_test
            return DeliveredOrder(
                order=order,
                delivery=Delivery(self.box.decrypt(item.payload_enc), item.id, test_mode),
                subscription=sub,
            )

    async def payment_of_user(self, payment_id: int, user_id: int) -> Payment:
        async with self.uow() as uow:
            payment = await uow.payments.get(payment_id)
            if payment is None or await uow.orders.get_for_user(payment.order_id, user_id) is None:
                raise NotFoundError()
            return payment

    # ------------------------------------------------------------------ internals

    async def _pending_locked(self, uow: UnitOfWork, order_id: int, user_id: int) -> Order:
        order = await uow.orders.lock(order_id)
        if order is None or order.user_id != user_id:
            raise NotFoundError("order_not_found", order_id=str(OrderId(order_id)))
        if order.status is OrderStatus.PENDING and order.expires_at <= self.clock():
            await self._close(uow, order, OrderStatus.EXPIRED, self.clock())
            await uow.commit()
            raise OrderExpiredError()
        if order.status is OrderStatus.EXPIRED:
            raise OrderExpiredError()
        if order.status is not OrderStatus.PENDING:
            raise ConflictError("order_not_payable")
        return order

    @staticmethod
    async def _close(uow: UnitOfWork, order: Order, status: OrderStatus, now: datetime) -> None:
        order.status = status
        order.cancelled_at = now
        await uow.stock.release(order.id)

    @staticmethod
    async def _subscribe(
        uow: UnitOfWork, order: Order, product: Product, now: datetime
    ) -> Subscription:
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
