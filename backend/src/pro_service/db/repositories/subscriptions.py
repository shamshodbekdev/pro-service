from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import func, select

from pro_service.db.models import Subscription
from pro_service.db.repositories.base import Repository
from pro_service.domain.enums import SubscriptionStatus


class SubscriptionRepository(Repository[Subscription]):
    model = Subscription

    async def active_for_user(self, user_id: int, now: datetime) -> Sequence[Subscription]:
        stmt = (
            select(Subscription)
            .where(
                Subscription.user_id == user_id,
                Subscription.status == SubscriptionStatus.ACTIVE,
                Subscription.expires_at > now,
            )
            .order_by(Subscription.expires_at)
        )
        return (await self.session.execute(stmt)).scalars().all()

    async def count_active(self, user_id: int, now: datetime) -> int:
        stmt = select(func.count()).where(
            Subscription.user_id == user_id,
            Subscription.status == SubscriptionStatus.ACTIVE,
            Subscription.expires_at > now,
        )
        return int((await self.session.execute(stmt)).scalar_one())

    async def get_for_user(self, sub_id: int, user_id: int) -> Subscription | None:
        stmt = select(Subscription).where(
            Subscription.id == sub_id, Subscription.user_id == user_id
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def by_order(self, order_id: int) -> Subscription | None:
        stmt = select(Subscription).where(Subscription.order_id == order_id)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def expiring_between(
        self, start: datetime, end: datetime, *, flag: str
    ) -> Sequence[Subscription]:
        column = getattr(Subscription, flag)
        stmt = select(Subscription).where(
            Subscription.status == SubscriptionStatus.ACTIVE,
            Subscription.expires_at > start,
            Subscription.expires_at <= end,
            column.is_(False),
        )
        return (await self.session.execute(stmt)).scalars().all()

    async def lapsed(self, now: datetime) -> Sequence[Subscription]:
        stmt = select(Subscription).where(
            Subscription.status == SubscriptionStatus.ACTIVE, Subscription.expires_at <= now
        )
        return (await self.session.execute(stmt)).scalars().all()
