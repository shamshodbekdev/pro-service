"""Active subscriptions, auto-renew and renewal."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from pro_service.core.exceptions import NotFoundError
from pro_service.db.base import utcnow
from pro_service.db.models import Order, Subscription
from pro_service.db.uow import UowFactory
from pro_service.services.checkout import CheckoutService


@dataclass(frozen=True, slots=True)
class SubscriptionView:
    subscription: Subscription
    days_left: int
    progress: float  # 0..1 of the period already used

    @staticmethod
    def of(sub: Subscription, now: datetime) -> SubscriptionView:
        total = max(1.0, (sub.expires_at - sub.starts_at).total_seconds())
        left = max(0.0, (sub.expires_at - now).total_seconds())
        used = 0.0 if now < sub.starts_at else min(1.0, 1 - left / total)
        return SubscriptionView(sub, days_left=-(-int(left) // 86400), progress=round(used, 3))


class SubscriptionService:
    def __init__(self, uow: UowFactory, checkout: CheckoutService) -> None:
        self._uow = uow
        self._checkout = checkout

    async def active(self, user_id: int) -> list[SubscriptionView]:
        now = utcnow()
        async with self._uow() as uow:
            subs = await uow.subscriptions.active_for_user(user_id, now)
        # Hide subscriptions that were already renewed into a newer one.
        return [SubscriptionView.of(s, now) for s in subs if not s.renewed_by_order_id]

    async def set_auto_renew(self, sub_id: int, user_id: int, enabled: bool) -> Subscription:
        async with self._uow() as uow:
            sub = await uow.subscriptions.get_for_user(sub_id, user_id)
            if sub is None:
                raise NotFoundError()
            sub.auto_renew = enabled
            await uow.commit()
            return sub

    async def renew(self, sub_id: int, user_id: int) -> Order:
        """Create a renewal order; once paid the new period starts when the old one ends."""
        async with self._uow() as uow:
            sub = await uow.subscriptions.get_for_user(sub_id, user_id)
            if sub is None:
                raise NotFoundError()
            product_id = sub.product_id
        return await self._checkout.create_order(user_id, product_id, renewal_of=sub_id)
