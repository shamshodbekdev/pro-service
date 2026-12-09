from __future__ import annotations

from sqlalchemy import func, select, update

from pro_service.db.models import PromoCode, PromoRedemption
from pro_service.db.repositories.base import Repository


class PromoRepository(Repository[PromoCode]):
    model = PromoCode

    async def by_code(self, code: str) -> PromoCode | None:
        stmt = select(PromoCode).where(func.upper(PromoCode.code) == code.strip().upper())
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def user_redemptions(self, promo_id: int, user_id: int) -> int:
        stmt = select(func.count()).where(
            PromoRedemption.promo_code_id == promo_id, PromoRedemption.user_id == user_id
        )
        return int((await self.session.execute(stmt)).scalar_one())

    async def redeem(self, promo_id: int, user_id: int, order_id: int) -> None:
        self.session.add(
            PromoRedemption(promo_code_id=promo_id, user_id=user_id, order_id=order_id)
        )
        await self.session.execute(
            update(PromoCode)
            .where(PromoCode.id == promo_id)
            .values(used_count=PromoCode.used_count + 1)
        )
