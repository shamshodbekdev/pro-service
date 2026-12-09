from __future__ import annotations

from dataclasses import dataclass

from pro_service.core.exceptions import NotFoundError
from pro_service.db.base import utcnow
from pro_service.db.models import User
from pro_service.db.uow import UowFactory


@dataclass(frozen=True, slots=True)
class ProfileView:
    user: User
    purchases: int
    spent_tiyin: int
    active_subscriptions: int
    invited: int


class ProfileService:
    def __init__(self, uow: UowFactory) -> None:
        self._uow = uow

    async def view(self, user_id: int) -> ProfileView:
        async with self._uow() as uow:
            user = await uow.users.get(user_id)
            if user is None:
                raise NotFoundError()
            purchases, spent = await uow.orders.user_stats(user_id)
            active = await uow.subscriptions.count_active(user_id, utcnow())
            invited = await uow.referral.invited_count(user_id)
        return ProfileView(user, purchases, spent, active, invited)
