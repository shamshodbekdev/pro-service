"""Active subscriptions, auto-renew and renewal."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from pro_service.core.exceptions import NotFoundError
from pro_service.db.base import utcnow
from pro_service.db.models import Order, Subscription
from pro_service.db.uow import UowFactory
from pro_service.domain.enums import SubscriptionStatus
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


@dataclass(frozen=True, slots=True)
class Reminder:
    subscription: Subscription
    days_left: int


class SubscriptionService:
    def __init__(
        self,
        uow: UowFactory,
        checkout: CheckoutService,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._uow = uow
        self._checkout = checkout
        self._clock = clock

    async def active(self, user_id: int) -> list[SubscriptionView]:
        now = self._clock()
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

    # ------------------------------------------------------------------ jobs

    async def due_reminders(self) -> list[Reminder]:
        """Subscriptions that reach 3 days / 1 day before the end (scheduler job).

        Flags are set in the same transaction, before anything is sent, so a reminder is
        sent at most once even if the job runs twice. A subscription that is already inside
        the last day gets only the 1-day reminder.
        """
        now = self._clock()
        due: list[Reminder] = []
        async with self._uow() as uow:
            for sub in await uow.subscriptions.expiring_between(
                now, now + timedelta(days=1), flag="reminded_1d"
            ):
                sub.reminded_1d = sub.reminded_3d = True
                due.append(Reminder(sub, SubscriptionView.of(sub, now).days_left))
            for sub in await uow.subscriptions.expiring_between(
                now + timedelta(days=1), now + timedelta(days=3), flag="reminded_3d"
            ):
                sub.reminded_3d = True
                due.append(Reminder(sub, SubscriptionView.of(sub, now).days_left))
            await uow.commit()
        return [r for r in due if not r.subscription.renewed_by_order_id]

    async def expire_lapsed(self) -> list[Subscription]:
        """Mark ended subscriptions expired; returns those the user should hear about
        (a subscription already renewed into a newer one ends silently)."""
        now = self._clock()
        async with self._uow() as uow:
            lapsed = list(await uow.subscriptions.lapsed(now))
            for sub in lapsed:
                sub.status = SubscriptionStatus.EXPIRED
            await uow.commit()
        return [s for s in lapsed if not s.renewed_by_order_id]
