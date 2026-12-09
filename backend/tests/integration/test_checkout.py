import asyncio

import pytest
from sqlalchemy import func, select

from pro_service.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    OrderExpiredError,
    OutOfStockError,
    PromoError,
)
from pro_service.db.models import PromoCode, StockItem
from pro_service.domain.enums import (
    OrderStatus,
    PaymentMethod,
    PaymentStatus,
    PromoKind,
    StockStatus,
)
from pro_service.payments.base import PaymentEvent

from .conftest import World

pytestmark = pytest.mark.integration


async def _stock(world: World, product_id: int, status: StockStatus) -> int:
    async with world.uow() as uow:
        q = select(func.count()).where(
            StockItem.product_id == product_id, StockItem.status == status
        )
        return int((await uow.session.execute(q)).scalar_one())


async def test_order_reserves_stock_and_payment_delivers(world: World) -> None:
    await world.user(1)
    product = await world.product(price=75_000, stock=2)
    order = await world.checkout.create_order(1, product.id)
    assert order.status is OrderStatus.PENDING
    assert order.total_tiyin == 7_500_000
    assert order.public_id == f"BOT-{order.id}"
    assert await _stock(world, product.id, StockStatus.RESERVED) == 1

    payment = await world.checkout.start_payment(order.id, 1, PaymentMethod.PAYME)
    assert payment.provider == "demo"
    assert payment.pay_url and payment.external_id in payment.pay_url

    hook_calls = []

    async def hook(outcome) -> None:  # type: ignore[no-untyped-def]
        hook_calls.append(outcome)

    world.checkout.post_payment_hooks.append(hook)
    outcome = await world.checkout.demo_confirm(payment.external_id, 1)
    assert outcome.order.status is OrderStatus.DELIVERED
    assert outcome.delivery is not None and outcome.delivery.test_mode
    assert outcome.delivery.credentials.startswith(f"login-{product.id}-")
    assert outcome.subscription is not None
    assert outcome.stock_left == 1 and outcome.low_stock
    assert await _stock(world, product.id, StockStatus.SOLD) == 1
    assert len(hook_calls) == 1

    # Idempotent: replaying the same provider event changes nothing.
    again = await world.checkout.handle_payment_event(
        PaymentEvent("demo", payment.external_id, payment.amount_tiyin, True)
    )
    assert again.already_processed
    assert await _stock(world, product.id, StockStatus.SOLD) == 1
    assert len(hook_calls) == 1
    bundle = await world.checkout.delivered(order.id, 1)
    assert bundle.delivery.credentials == outcome.delivery.credentials
    assert bundle.delivery.test_mode and bundle.subscription is not None
    paid = await world.checkout.payment_of_user(payment.id, 1)
    assert paid.status is PaymentStatus.SUCCEEDED
    with pytest.raises(NotFoundError):
        await world.checkout.payment_of_user(payment.id, 999)


async def test_out_of_stock(world: World) -> None:
    await world.user(1)
    await world.user(2)
    product = await world.product(stock=1)
    await world.checkout.create_order(1, product.id)
    with pytest.raises(OutOfStockError):
        await world.checkout.create_order(2, product.id)


async def test_concurrent_orders_never_share_a_stock_item(world: World) -> None:
    product = await world.product(stock=3)
    for uid in range(10, 18):
        await world.user(uid)
    results = await asyncio.gather(
        *(world.checkout.create_order(uid, product.id) for uid in range(10, 18)),
        return_exceptions=True,
    )
    ok = [r for r in results if not isinstance(r, BaseException)]
    failed = [r for r in results if isinstance(r, OutOfStockError)]
    assert len(ok) == 3 and len(failed) == 5
    async with world.uow() as uow:
        q = select(StockItem.order_id).where(StockItem.product_id == product.id)
        order_ids = list((await uow.session.execute(q)).scalars())
    assert sorted(order_ids) == sorted(o.id for o in ok)


async def test_new_order_replaces_previous_pending(world: World) -> None:
    await world.user(1)
    product = await world.product(stock=1)
    first = await world.checkout.create_order(1, product.id)
    second = await world.checkout.create_order(1, product.id)
    assert (await world.checkout.get_order(first.id, 1)).status is OrderStatus.CANCELLED
    assert second.status is OrderStatus.PENDING


async def test_expiry_releases_stock_and_blocks_payment(world: World) -> None:
    await world.user(1)
    product = await world.product(stock=1)
    order = await world.checkout.create_order(1, product.id)
    payment = await world.checkout.start_payment(order.id, 1, PaymentMethod.CLICK)
    world.clock.advance(minutes=16)
    with pytest.raises(OrderExpiredError):
        await world.checkout.demo_confirm(payment.external_id, 1)
    assert await _stock(world, product.id, StockStatus.AVAILABLE) == 1
    expired = await world.checkout.expire_due()
    assert expired == []  # already expired by the pre-check
    with pytest.raises(OrderExpiredError):
        await world.checkout.start_payment(order.id, 1, PaymentMethod.CLICK)


async def test_expire_job(world: World) -> None:
    await world.user(1)
    product = await world.product(stock=1)
    order = await world.checkout.create_order(1, product.id)
    world.clock.advance(minutes=15, seconds=1)
    expired = await world.checkout.expire_due()
    assert [o.id for o in expired] == [order.id]
    assert await _stock(world, product.id, StockStatus.AVAILABLE) == 1


async def test_late_webhook_for_expired_order_still_delivers(world: World) -> None:
    await world.user(1)
    product = await world.product(stock=2)
    order = await world.checkout.create_order(1, product.id)
    payment = await world.checkout.start_payment(order.id, 1, PaymentMethod.PAYME)
    world.clock.advance(minutes=20)
    await world.checkout.expire_due()
    outcome = await world.checkout.handle_payment_event(
        PaymentEvent("demo", payment.external_id, payment.amount_tiyin, True)
    )
    assert outcome.order.status is OrderStatus.DELIVERED


async def test_amount_mismatch_is_rejected(world: World) -> None:
    await world.user(1)
    product = await world.product()
    order = await world.checkout.create_order(1, product.id)
    payment = await world.checkout.start_payment(order.id, 1, PaymentMethod.PAYME)
    with pytest.raises(ConflictError):
        await world.checkout.handle_payment_event(
            PaymentEvent("demo", payment.external_id, payment.amount_tiyin - 100, True)
        )


async def test_failed_event_and_demo_cancel(world: World) -> None:
    await world.user(1)
    product = await world.product()
    order = await world.checkout.create_order(1, product.id)
    p1 = await world.checkout.start_payment(order.id, 1, PaymentMethod.PAYME)
    out = await world.checkout.handle_payment_event(
        PaymentEvent("demo", p1.external_id, p1.amount_tiyin, False)
    )
    assert out.payment.status is PaymentStatus.CANCELLED
    p2 = await world.checkout.start_payment(order.id, 1, PaymentMethod.PAYME)
    assert p2.id != p1.id
    p2_again = await world.checkout.start_payment(order.id, 1, PaymentMethod.PAYME)
    assert p2_again.id == p2.id  # reused while still open
    await world.checkout.demo_cancel(p2.external_id, 1)
    assert (await world.checkout.get_order(order.id, 1)).status is OrderStatus.PENDING
    await world.checkout.cancel_order(order.id, 1)
    assert (await world.checkout.get_order(order.id, 1)).status is OrderStatus.CANCELLED


async def test_other_users_cannot_touch_orders(world: World) -> None:
    await world.user(1)
    await world.user(2)
    product = await world.product()
    order = await world.checkout.create_order(1, product.id)
    payment = await world.checkout.start_payment(order.id, 1, PaymentMethod.PAYME)
    with pytest.raises(NotFoundError):
        await world.checkout.get_order(order.id, 2)
    with pytest.raises(NotFoundError):
        await world.checkout.demo_confirm(payment.external_id, 2)
    with pytest.raises(NotFoundError):
        await world.checkout.find_order(f"BOT-{order.id}", 2)
    assert (await world.checkout.find_order(f"bot{order.id}", 1)).id == order.id


async def test_unregistered_and_banned_users_cannot_order(world: World) -> None:
    await world.user(1, registered=False)
    product = await world.product()
    with pytest.raises(ForbiddenError):
        await world.checkout.create_order(1, product.id)
    await world.user(2)
    async with world.uow() as uow:
        u = await uow.users.get(2)
        assert u is not None
        u.is_banned = True
        await uow.commit()
    with pytest.raises(ForbiddenError, match="banned"):
        await world.checkout.create_order(2, product.id)


async def test_promo_codes(world: World) -> None:
    await world.user(1)
    product = await world.product(price=99_999)
    other = await world.product(price=50_000)
    async with world.uow() as uow:
        uow.session.add(PromoCode(code="TEN", kind=PromoKind.PERCENT, value=10, per_user_limit=1))
        fixed = PromoCode(code="FIX", kind=PromoKind.FIXED, value=200_000_00, max_uses=1)
        fixed.products = [await uow.products.get(other.id)]  # type: ignore[list-item]
        uow.session.add(fixed)
        await uow.commit()

    order = await world.checkout.create_order(1, product.id, promo_code="ten")
    assert order.discount_tiyin == 9_999_00 and order.total_tiyin == 90_000_00
    with pytest.raises(PromoError, match="promo_not_applicable"):
        await world.checkout.apply_promo(order.id, 1, "FIX")
    with pytest.raises(PromoError, match="promo_invalid"):
        await world.checkout.apply_promo(order.id, 1, "NOPE")
    order = await world.checkout.apply_promo(order.id, 1, None)
    assert order.total_tiyin == 99_999_00
    order = await world.checkout.apply_promo(order.id, 1, "TEN")
    payment = await world.checkout.start_payment(order.id, 1, PaymentMethod.PAYME)
    await world.checkout.demo_confirm(payment.external_id, 1)
    with pytest.raises(PromoError, match="promo_limit"):
        await world.checkout.create_order(1, product.id, promo_code="TEN")

    free = await world.checkout.create_order(1, other.id, promo_code="FIX")
    assert free.total_tiyin == 0  # discount capped at price


async def test_referral_points_registration_and_purchase(world: World) -> None:
    await world.user(100)
    await world.user(200, referrer=100, registered=False)
    result = await world.accounts.register(200, full_name="Ali Valiyev", phone="998 90 123 45 67")
    assert result.referrer_awarded and result.referrer_id == 100
    again = await world.accounts.register(200, full_name="Ali Valiyev", phone="+998901234567")
    assert not again.referrer_awarded

    product = await world.product()
    order = await world.checkout.create_order(200, product.id)
    payment = await world.checkout.start_payment(order.id, 200, PaymentMethod.PAYME)
    outcome = await world.checkout.demo_confirm(payment.external_id, 200)
    assert outcome.referrer_id == 100 and outcome.referrer_points == 100

    view = await world.referral.view(100)
    assert view.my_points == 101 and view.my_total_points == 101
    assert view.invited == 1 and view.my_place == 1
    assert view.leaderboard[0].user_id == 100

    # Unpaid orders give nothing.
    order2 = await world.checkout.create_order(200, product.id)
    await world.checkout.cancel_order(order2.id, 200)
    assert (await world.referral.view(100)).my_points == 101


async def test_renewal_extends_from_current_expiry(world: World) -> None:
    await world.user(1)
    product = await world.product(stock=3, days=30)
    order = await world.checkout.create_order(1, product.id, auto_renew=True)
    p = await world.checkout.start_payment(order.id, 1, PaymentMethod.PAYME)
    first = await world.checkout.demo_confirm(p.external_id, 1)
    assert first.subscription is not None and first.subscription.auto_renew

    world.clock.advance(days=10)
    renewal = await world.subscriptions.renew(first.subscription.id, 1)
    assert renewal.renewal_of_id == first.subscription.id and renewal.auto_renew
    p2 = await world.checkout.start_payment(renewal.id, 1, PaymentMethod.CLICK)
    second = await world.checkout.demo_confirm(p2.external_id, 1)
    assert second.subscription is not None
    assert second.subscription.starts_at == first.subscription.expires_at
    active = await world.subscriptions.active(1)
    assert [v.subscription.id for v in active] == [second.subscription.id]
    await world.subscriptions.set_auto_renew(second.subscription.id, 1, False)
    assert not (await world.subscriptions.active(1))[0].subscription.auto_renew
