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
    ValidationError,
)
from pro_service.db.models import AuditLog, Payment, PromoCode, Receipt, StockItem
from pro_service.domain.enums import (
    DeliveryType,
    OrderStatus,
    PaymentMethod,
    PaymentStatus,
    PromoKind,
    ReceiptStatus,
    StockStatus,
)
from pro_service.services.checkout import ReceiptFile

from .conftest import ADMIN, CARD_NUMBER, World

pytestmark = pytest.mark.integration

OTHER_ADMIN = 6586600123


async def _stock(world: World, product_id: int, status: StockStatus) -> int:
    async with world.uow() as uow:
        q = select(func.count()).where(
            StockItem.product_id == product_id, StockItem.status == status
        )
        return int((await uow.session.execute(q)).scalar_one())


async def test_order_shows_card_and_receipt_approval_delivers(world: World) -> None:
    await world.user(1)
    product = await world.product(price=75_000, stock=2)
    order = await world.checkout.create_order(1, product.id)
    assert order.status is OrderStatus.AWAITING_PAYMENT
    assert order.payment_method is PaymentMethod.CARD
    assert order.total_tiyin == 7_500_000
    assert order.public_id == f"BOT-{order.id}"
    assert order.card_snapshot is not None and order.card_snapshot["number"] == CARD_NUMBER
    assert order.card_snapshot["holder_name"] == "ALI VALIYEV"
    assert await _stock(world, product.id, StockStatus.RESERVED) == 1

    hook_calls = []

    async def hook(outcome) -> None:  # type: ignore[no-untyped-def]
        hook_calls.append(outcome)

    world.checkout.post_payment_hooks.append(hook)

    reviewed, receipt = await world.checkout.submit_receipt(
        order.id, 1, ReceiptFile(kind="photo", file_id="AgAC-1")
    )
    assert reviewed.status is OrderStatus.PENDING_REVIEW
    assert receipt.status is ReceiptStatus.PENDING
    # Under review: the customer can neither cancel nor send a second receipt.
    with pytest.raises(ConflictError, match="order_under_review"):
        await world.checkout.cancel_order(order.id, 1)
    with pytest.raises(ConflictError, match="order_under_review"):
        await world.receipt(order.id, 1)

    result = await world.checkout.approve(order.id, admin_id=ADMIN)
    assert result.handled and result.reviewer_id == ADMIN
    outcome = result.outcome
    assert outcome is not None
    assert outcome.order.status is OrderStatus.DELIVERED
    assert outcome.delivery is not None and outcome.delivery.source is DeliveryType.STOCK
    assert outcome.delivery.credentials.startswith(f"login-{product.id}-")
    assert outcome.subscription is not None
    assert outcome.stock_left == 1 and outcome.low_stock
    assert outcome.payment.provider == "manual"
    assert outcome.payment.status is PaymentStatus.SUCCEEDED
    assert await _stock(world, product.id, StockStatus.SOLD) == 1
    assert len(hook_calls) == 1

    bundle = await world.checkout.delivered(order.id, 1)
    assert bundle.delivery.credentials == outcome.delivery.credentials
    assert bundle.subscription is not None
    async with world.uow() as uow:
        actions = list(
            (await uow.session.execute(select(AuditLog.action, AuditLog.admin_id))).all()
        )
    assert ("payment.approve", ADMIN) in actions

    # Approving again does nothing: the first decision stands.
    again = await world.checkout.approve(order.id, admin_id=OTHER_ADMIN)
    assert not again.handled and again.reviewer_id == ADMIN
    assert len(hook_calls) == 1


async def test_double_approve_race_pays_once(world: World) -> None:
    await world.user(1)
    product = await world.product(stock=3)
    order = await world.checkout.create_order(1, product.id)
    await world.receipt(order.id, 1)

    results = await asyncio.gather(
        world.checkout.approve(order.id, admin_id=ADMIN),
        world.checkout.approve(order.id, admin_id=OTHER_ADMIN),
        world.checkout.reject(order.id, "late click", admin_id=OTHER_ADMIN),
    )
    handled = [r for r in results if r.handled]
    assert len(handled) == 1
    winner = handled[0].reviewer_id
    for r in results:
        if not r.handled:
            assert r.reviewer_id == winner  # the loser learns who handled it
    async with world.uow() as uow:
        payments = (
            await uow.session.execute(select(func.count()).select_from(Payment))
        ).scalar_one()
    final = await world.checkout.get_order(order.id, 1)
    if final.status is OrderStatus.DELIVERED:
        assert payments == 1
        assert await _stock(world, product.id, StockStatus.SOLD) == 1
    else:
        assert final.status is OrderStatus.REJECTED and payments == 0


async def test_reject_then_resend_and_approve(world: World) -> None:
    await world.user(1)
    product = await world.product()
    order = await world.checkout.create_order(1, product.id)
    await world.receipt(order.id, 1)
    with pytest.raises(ValidationError, match="reason_required"):
        await world.checkout.reject(order.id, "   ", admin_id=ADMIN)
    world.clock.advance(minutes=25)
    result = await world.checkout.reject(order.id, "Summa mos emas", admin_id=ADMIN)
    assert result.handled
    rejected = await world.checkout.get_order(order.id, 1)
    assert rejected.status is OrderStatus.REJECTED
    assert rejected.reject_reason == "Summa mos emas"
    # A fresh window to send the correct receipt.
    assert rejected.expires_at > world.clock()  # type: ignore[operator]
    latest = await world.checkout.latest_receipt(order.id)
    assert latest is not None and latest.status is ReceiptStatus.REJECTED

    world.clock.advance(minutes=10)
    await world.receipt(order.id, 1)
    assert (await world.checkout.get_order(order.id, 1)).reject_reason is None
    paid = await world.checkout.approve(order.id, admin_id=ADMIN)
    assert paid.handled and paid.order.status is OrderStatus.DELIVERED
    async with world.uow() as uow:
        statuses = sorted(
            r.value for r in (await uow.session.execute(select(Receipt.status))).scalars()
        )
    assert statuses == ["approved", "rejected"]


async def test_rejected_order_can_be_cancelled(world: World) -> None:
    await world.user(1)
    product = await world.product(stock=1)
    order = await world.checkout.create_order(1, product.id)
    await world.receipt(order.id, 1)
    await world.checkout.reject(order.id, "unreadable", admin_id=ADMIN)
    await world.checkout.cancel_order(order.id, 1)
    assert (await world.checkout.get_order(order.id, 1)).status is OrderStatus.CANCELLED
    assert await _stock(world, product.id, StockStatus.AVAILABLE) == 1


async def test_receipt_reminders_once(world: World) -> None:
    await world.user(1)
    product = await world.product()
    order = await world.checkout.create_order(1, product.id)
    await world.receipt(order.id, 1)
    assert await world.checkout.due_receipt_reminders() == []
    world.clock.advance(minutes=11)
    due = await world.checkout.due_receipt_reminders()
    assert [r.order_id for r in due] == [order.id]
    assert await world.checkout.due_receipt_reminders() == []  # reminded already


async def test_receipt_kind_validated(world: World) -> None:
    await world.user(1)
    order = await world.checkout.create_order(1, (await world.product()).id)
    with pytest.raises(ValidationError, match="receipt_invalid"):
        await world.checkout.submit_receipt(order.id, 1, ReceiptFile(kind="sticker"))


async def test_no_active_card_means_no_orders(world: World) -> None:
    await world.user(1)
    product = await world.product()
    async with world.uow() as uow:
        for card in await uow.cards.all():
            card.is_active = False
        await uow.commit()
    with pytest.raises(ConflictError, match="payments_unavailable"):
        await world.checkout.create_order(1, product.id)


async def test_card_rotation_and_primary(world: World) -> None:
    await world.user(1)
    await world.card("9860111122223333", primary=False)
    product = await world.product(stock=5)
    first = await world.checkout.create_order(1, product.id)
    second = await world.checkout.create_order(1, product.id)
    assert first.card_snapshot and second.card_snapshot
    assert first.card_snapshot["number"] == second.card_snapshot["number"] == CARD_NUMBER

    await world.runtime.update({"card_strategy": "round_robin"}, admin_id=ADMIN)
    numbers = set()
    for _ in range(2):
        world.clock.advance(seconds=1)
        order = await world.checkout.create_order(1, product.id)
        assert order.card_snapshot
        numbers.add(order.card_snapshot["number"])
    assert numbers == {CARD_NUMBER, "9860111122223333"}


async def test_out_of_stock_on_order(world: World) -> None:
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


async def test_new_order_replaces_previous_open_one(world: World) -> None:
    await world.user(1)
    product = await world.product(stock=1)
    first = await world.checkout.create_order(1, product.id)
    second = await world.checkout.create_order(1, product.id)
    assert (await world.checkout.get_order(first.id, 1)).status is OrderStatus.CANCELLED
    assert second.status is OrderStatus.AWAITING_PAYMENT


async def test_order_under_review_is_not_replaced(world: World) -> None:
    await world.user(1)
    product = await world.product(stock=2)
    first = await world.checkout.create_order(1, product.id)
    await world.receipt(first.id, 1)
    await world.checkout.create_order(1, product.id)
    assert (await world.checkout.get_order(first.id, 1)).status is OrderStatus.PENDING_REVIEW


async def test_expiry_releases_stock_and_blocks_receipt(world: World) -> None:
    await world.user(1)
    product = await world.product(stock=1)
    order = await world.checkout.create_order(1, product.id)
    world.clock.advance(minutes=31)
    with pytest.raises(OrderExpiredError):
        await world.receipt(order.id, 1)
    assert await _stock(world, product.id, StockStatus.AVAILABLE) == 1
    assert (await world.checkout.get_order(order.id, 1)).status is OrderStatus.EXPIRED


async def test_expire_job_skips_orders_under_review(world: World) -> None:
    await world.user(1)
    await world.user(2)
    product = await world.product(stock=2)
    order = await world.checkout.create_order(1, product.id)
    reviewed = await world.checkout.create_order(2, product.id)
    await world.receipt(reviewed.id, 2)
    world.clock.advance(minutes=30, seconds=1)
    expired = await world.checkout.expire_due()
    assert [o.id for o in expired] == [order.id]
    assert await _stock(world, product.id, StockStatus.AVAILABLE) == 1
    # Money may already be on the card: a receipt under review never expires.
    assert (await world.checkout.get_order(reviewed.id, 2)).status is OrderStatus.PENDING_REVIEW
    assert (await world.checkout.approve(reviewed.id, admin_id=ADMIN)).handled


async def test_other_users_cannot_touch_orders(world: World) -> None:
    await world.user(1)
    await world.user(2)
    product = await world.product()
    order = await world.checkout.create_order(1, product.id)
    with pytest.raises(NotFoundError):
        await world.checkout.get_order(order.id, 2)
    with pytest.raises(NotFoundError):
        await world.receipt(order.id, 2)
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
    await world.receipt(order.id, 1)
    with pytest.raises(ConflictError):  # the amount is fixed once the receipt is sent
        await world.checkout.apply_promo(order.id, 1, None)
    await world.checkout.approve(order.id, admin_id=ADMIN)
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
    outcome = (await world.pay(order)).outcome
    assert outcome is not None
    assert outcome.referrer_id == 100 and outcome.referrer_points == 100

    view = await world.referral.view(100)
    assert view.my_points == 101 and view.my_total_points == 101
    assert view.invited == 1 and view.my_place == 1
    assert view.leaderboard[0].user_id == 100

    # Rejected or cancelled orders give nothing.
    order2 = await world.checkout.create_order(200, product.id)
    await world.receipt(order2.id, 200)
    await world.checkout.reject(order2.id, "no", admin_id=ADMIN)
    await world.checkout.cancel_order(order2.id, 200)
    assert (await world.referral.view(100)).my_points == 101


async def test_renewal_extends_from_current_expiry(world: World) -> None:
    await world.user(1)
    product = await world.product(stock=3, days=30)
    order = await world.checkout.create_order(1, product.id, auto_renew=True)
    first = (await world.pay(order)).outcome
    assert first is not None and first.subscription is not None
    assert first.subscription.auto_renew

    world.clock.advance(days=10)
    renewal = await world.subscriptions.renew(first.subscription.id, 1)
    assert renewal.renewal_of_id == first.subscription.id and renewal.auto_renew
    second = (await world.pay(renewal)).outcome
    assert second is not None and second.subscription is not None
    assert second.subscription.starts_at == first.subscription.expires_at
    active = await world.subscriptions.active(1)
    assert [v.subscription.id for v in active] == [second.subscription.id]
    await world.subscriptions.set_auto_renew(second.subscription.id, 1, False)
    assert not (await world.subscriptions.active(1))[0].subscription.auto_renew


async def test_manual_delivery_product(world: World) -> None:
    await world.user(1)
    product = await world.product(stock=0, delivery=DeliveryType.MANUAL)
    order = await world.checkout.create_order(1, product.id)
    outcome = (await world.pay(order)).outcome
    assert outcome is not None and outcome.needs_manual_delivery
    assert outcome.order.status is OrderStatus.PAID

    delivered = await world.fulfillment.deliver_manually(
        order.id, "Login: a@b.c\nPassword: x<y>", admin_id=ADMIN
    )
    assert delivered.status is OrderStatus.DELIVERED
    bundle = await world.checkout.delivered(order.id, 1)
    assert bundle.delivery.credentials == "Login: a@b.c\nPassword: x<y>"
    with pytest.raises(ConflictError):
        await world.fulfillment.deliver_manually(order.id, "again", admin_id=ADMIN)


async def test_stock_runs_out_after_payment_needs_attention(world: World) -> None:
    """Reserved item removed by hand: the paid order waits for an admin, never lost."""
    await world.user(1)
    product = await world.product(stock=1)
    order = await world.checkout.create_order(1, product.id)
    async with world.uow() as uow:
        item = (
            await uow.session.execute(select(StockItem).where(StockItem.order_id == order.id))
        ).scalar_one()
        await uow.session.delete(item)
        await uow.commit()
    outcome = (await world.pay(order)).outcome
    assert outcome is not None and outcome.attention == "out_of_stock"
    assert outcome.order.status is OrderStatus.NEEDS_ATTENTION

    with pytest.raises(ConflictError, match="out_of_stock"):
        await world.fulfillment.retry(order.id, admin_id=ADMIN)
    await world.admin_stock(product.id, "new-login:pass")
    retried = await world.fulfillment.retry(order.id, admin_id=ADMIN)
    assert retried.status is OrderStatus.DELIVERED
    assert (await world.checkout.delivered(order.id, 1)).delivery.credentials == "new-login:pass"


async def test_refund_marks_payment_and_subscription(world: World) -> None:
    await world.user(1)
    product = await world.product()
    order = await world.checkout.create_order(1, product.id)
    await world.pay(order)
    refunded = await world.fulfillment.refund(order.id, admin_id=ADMIN, note="customer asked")
    assert refunded.status is OrderStatus.REFUNDED
    async with world.uow() as uow:
        payment = (await uow.session.execute(select(Payment))).scalar_one()
    assert payment.status is PaymentStatus.REFUNDED
    assert await world.subscriptions.active(1) == []
    with pytest.raises(ConflictError):
        await world.fulfillment.refund(order.id, admin_id=ADMIN, note=None)
