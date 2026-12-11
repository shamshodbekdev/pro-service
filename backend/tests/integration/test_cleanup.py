"""``pro-service cleanup-demo``: dry run changes nothing; the real run keeps real data."""

from __future__ import annotations

import hashlib

import pytest
from sqlalchemy import func, select

from pro_service.db.base import utcnow
from pro_service.db.models import (
    EmojiEntry,
    Order,
    Payment,
    Product,
    ReferralEvent,
    Review,
    StockItem,
    User,
)
from pro_service.domain.enums import (
    OrderStatus,
    PaymentMethod,
    PaymentStatus,
    ReferralKind,
    ReviewStatus,
    StockStatus,
)
from pro_service.seed.seeder import demo_credential
from pro_service.services.cleanup import cleanup_demo

from .conftest import World

pytestmark = pytest.mark.integration


async def _demo_purchase(world: World, user_id: int, product: Product) -> int:
    """A Stage-1 order: paid with the demo provider, delivered from demo stock."""
    now = utcnow()
    async with world.uow() as uow:
        order = Order(
            user_id=user_id,
            product_id=product.id,
            price_tiyin=product.price_tiyin,
            discount_tiyin=0,
            total_tiyin=product.price_tiyin,
            status=OrderStatus.DELIVERED,
            payment_method=PaymentMethod.PAYME,
            expires_at=now,
            paid_at=now,
            delivered_at=now,
            product_name=dict(product.name),
        )
        uow.orders.add(order)
        await uow.flush()
        uow.payments.add(
            Payment(
                order_id=order.id,
                provider="demo",
                method=PaymentMethod.PAYME,
                external_id=f"demo-{order.id}",
                amount_tiyin=order.total_tiyin,
                status=PaymentStatus.SUCCEEDED,
                raw={},
            )
        )
        uow.session.add(
            Review(
                order_id=order.id,
                user_id=user_id,
                product_id=product.id,
                rating=5,
                text="demo",
                status=ReviewStatus.APPROVED,
            )
        )
        uow.session.add(
            ReferralEvent(
                referrer_id=100,
                referee_id=user_id,
                kind=ReferralKind.PURCHASE,
                points=100,
                order_id=order.id,
            )
        )
        referrer = await uow.users.get(100)
        assert referrer is not None
        referrer.points += 100
        product_row = await uow.products.get(product.id)
        assert product_row is not None
        product_row.sold_count += 1
        await uow.commit()
        return order.id


async def _counts(world: World) -> dict[str, int]:
    async with world.uow() as uow:
        s = uow.session

        async def n(model: type) -> int:
            return int((await s.execute(select(func.count()).select_from(model))).scalar_one())

        return {
            "orders": await n(Order),
            "payments": await n(Payment),
            "reviews": await n(Review),
            "events": await n(ReferralEvent),
            "stock": await n(StockItem),
            "users": await n(User),
            "products": await n(Product),
        }


async def test_cleanup_demo(world: World) -> None:
    await world.user(100)
    await world.user(1, referrer=100)
    product = await world.product(stock=2)  # real stock: kept
    async with world.uow() as uow:
        for n in range(1, 4):
            payload = demo_credential(product.slug, n)
            uow.session.add(
                StockItem(
                    product_id=product.id,
                    payload_enc=world.box.encrypt(payload),
                    payload_hash=hashlib.sha256(payload.encode()).hexdigest(),
                    status=StockStatus.AVAILABLE,
                )
            )
        uow.session.add(EmojiEntry(key="pay.test", fallback="🧪"))
        await uow.commit()
    demo_order = await _demo_purchase(world, 1, product)

    # A real order paid through a receipt: kept with its payment.
    real = await world.checkout.create_order(1, product.id)
    await world.pay(real)

    before = await _counts(world)
    report = await cleanup_demo(world.uow, world.box, dry_run=True)
    assert report.dry_run
    assert report.order_ids == [demo_order]
    assert report.payments == 1 and report.reviews == 1
    assert report.referral_events == 1 and report.referral_points == 100
    assert report.stock_items == 3 and report.emoji_rows == 1
    assert await _counts(world) == before  # nothing changed

    report = await cleanup_demo(world.uow, world.box, dry_run=False)
    assert report.orders == 1
    after = await _counts(world)
    assert after["orders"] == before["orders"] - 1
    assert after["payments"] == before["payments"] - 1
    assert after["reviews"] == before["reviews"] - 1
    assert after["stock"] == before["stock"] - 3
    assert after["users"] == before["users"] and after["products"] == before["products"]
    async with world.uow() as uow:
        assert await uow.orders.get(real.id) is not None
        referrer = await uow.users.get(100)
        assert referrer is not None and referrer.points == 100  # the real purchase only
        product_row = await uow.products.get(product.id)
        assert product_row is not None and product_row.sold_count == 1
        emoji = (
            await uow.session.execute(select(EmojiEntry).where(EmojiEntry.key == "pay.test"))
        ).scalar_one_or_none()
        assert emoji is None

    again = await cleanup_demo(world.uow, world.box, dry_run=False)
    assert again.orders == 0 and again.stock_items == 0
