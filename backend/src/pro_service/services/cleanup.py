"""Remove Stage-1 demo data before going live (``pro-service cleanup-demo``).

What counts as demo:

* **orders** without a real payment: no payment from a non-demo provider and no receipt.
  Their payments, subscriptions, promo redemptions, receipts and reviews go with them
  (``ON DELETE CASCADE``); purchase referral events are deleted and their points taken
  back from the referrers; promo usage counters and ``sold_count`` are recomputed;
* **stock items** whose decrypted text is a seeded demo credential
  (``Login: demo-…@proservice.test``);
* the ``pay.test`` emoji registry row (the test-mode badge no longer exists).

Users, admins, the catalog, settings, the emoji registry, real stock and reviews of
real orders stay. Everything runs in one transaction; ``dry_run`` rolls it back after
counting, so the report is exactly what a real run would do.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from sqlalchemy import delete, exists, func, select, update

from pro_service.core.security import SecretBox
from pro_service.db.models import (
    EmojiEntry,
    Order,
    Payment,
    Product,
    PromoCode,
    PromoRedemption,
    Receipt,
    ReferralEvent,
    Review,
    StockItem,
    Subscription,
    User,
)
from pro_service.db.uow import UowFactory
from pro_service.domain.enums import PAID_STATUSES, ReferralKind

DEMO_CREDENTIAL = re.compile(r"^Login: demo-[a-z0-9-]+-\d{3}@proservice\.test\nPassword: DEMO-")
DEMO_EMOJI_KEYS = ("pay.test",)


@dataclass(slots=True)
class CleanupReport:
    orders: int = 0
    payments: int = 0
    subscriptions: int = 0
    reviews: int = 0
    promo_redemptions: int = 0
    referral_events: int = 0
    referral_points: int = 0
    stock_items: int = 0
    emoji_rows: int = 0
    dry_run: bool = True
    order_ids: list[int] = field(default_factory=list)

    def lines(self) -> list[str]:
        return [
            f"orders:            {self.orders} {self.order_ids[:20]}",
            f"payments:          {self.payments}",
            f"subscriptions:     {self.subscriptions}",
            f"reviews:           {self.reviews}",
            f"promo redemptions: {self.promo_redemptions}",
            f"referral events:   {self.referral_events} (−{self.referral_points} points)",
            f"demo stock items:  {self.stock_items}",
            f"emoji rows:        {self.emoji_rows}",
        ]


async def _count(session, stmt) -> int:  # type: ignore[no-untyped-def]
    return int(
        (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    )


async def cleanup_demo(uow_factory: UowFactory, box: SecretBox, *, dry_run: bool) -> CleanupReport:
    report = CleanupReport(dry_run=dry_run)
    async with uow_factory() as uow:
        s = uow.session
        real_payment = exists().where(Payment.order_id == Order.id, Payment.provider != "demo")
        has_receipt = exists().where(Receipt.order_id == Order.id)
        ids = list(
            (
                await s.execute(
                    select(Order.id).where(~real_payment, ~has_receipt).with_for_update()
                )
            ).scalars()
        )
        report.order_ids = ids
        report.orders = len(ids)
        if ids:
            report.payments = await _count(s, select(Payment.id).where(Payment.order_id.in_(ids)))
            report.subscriptions = await _count(
                s, select(Subscription.id).where(Subscription.order_id.in_(ids))
            )
            report.reviews = await _count(s, select(Review.id).where(Review.order_id.in_(ids)))
            report.promo_redemptions = await _count(
                s, select(PromoRedemption.id).where(PromoRedemption.order_id.in_(ids))
            )
            events = (
                await s.execute(
                    select(ReferralEvent.referrer_id, ReferralEvent.points).where(
                        ReferralEvent.kind == ReferralKind.PURCHASE,
                        ReferralEvent.order_id.in_(ids),
                    )
                )
            ).all()
            report.referral_events = len(events)
            report.referral_points = sum(int(points) for _, points in events)
            for referrer_id, points in events:
                await s.execute(
                    update(User)
                    .where(User.id == referrer_id)
                    .values(points=func.greatest(User.points - int(points), 0))
                )
            await s.execute(
                delete(ReferralEvent).where(
                    ReferralEvent.kind == ReferralKind.PURCHASE, ReferralEvent.order_id.in_(ids)
                )
            )

        demo_items = [
            item.id
            for item in (await s.execute(select(StockItem))).scalars()
            if DEMO_CREDENTIAL.match(_safe_decrypt(box, item.payload_enc))
        ]
        report.stock_items = len(demo_items)
        if demo_items:
            await s.execute(delete(StockItem).where(StockItem.id.in_(demo_items)))
        if ids:
            await s.execute(delete(Order).where(Order.id.in_(ids)))

        # Counters derived from orders: recomputed from what is left.
        paid_counts = (
            select(func.count(Order.id))
            .where(Order.product_id == Product.id, Order.status.in_(PAID_STATUSES))
            .scalar_subquery()
        )
        await s.execute(update(Product).values(sold_count=paid_counts))
        used = (
            select(func.count(PromoRedemption.id))
            .where(PromoRedemption.promo_code_id == PromoCode.id)
            .scalar_subquery()
        )
        await s.execute(update(PromoCode).values(used_count=used))

        report.emoji_rows = await _count(
            s, select(EmojiEntry.key).where(EmojiEntry.key.in_(DEMO_EMOJI_KEYS))
        )
        await s.execute(delete(EmojiEntry).where(EmojiEntry.key.in_(DEMO_EMOJI_KEYS)))

        if dry_run:
            await s.rollback()
        else:
            uow.audit.record(
                0,
                "cleanup.demo",
                "system",
                None,
                {
                    "orders": report.orders,
                    "stock_items": report.stock_items,
                    "reviews": report.reviews,
                },
            )
            await uow.commit()
    return report


def _safe_decrypt(box: SecretBox, token: bytes) -> str:
    try:
        return box.decrypt(token)
    except ValueError:
        return ""
