from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import func, select

from pro_service.db.models import Product, Review
from pro_service.db.repositories.base import Repository
from pro_service.domain.enums import ReviewStatus


class ReviewRepository(Repository[Review]):
    model = Review

    async def by_order(self, order_id: int) -> Review | None:
        stmt = select(Review).where(Review.order_id == order_id)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def approved(
        self,
        *,
        product_id: int | None = None,
        service: str | None = None,
        limit: int = 5,
        offset: int = 0,
    ) -> tuple[Sequence[Review], int]:
        stmt = select(Review).where(Review.status == ReviewStatus.APPROVED)
        if product_id is not None:
            stmt = stmt.where(Review.product_id == product_id)
        if service is not None:
            stmt = stmt.join(Product, Product.id == Review.product_id).where(
                Product.service == service
            )
        total = (
            await self.session.execute(select(func.count()).select_from(stmt.subquery()))
        ).scalar_one()
        rows = await self.session.execute(
            stmt.order_by(Review.id.desc()).limit(limit).offset(offset)
        )
        return rows.scalars().unique().all(), int(total)

    async def rating_by_product(self) -> dict[int, tuple[float, int]]:
        stmt = (
            select(Review.product_id, func.avg(Review.rating), func.count())
            .where(Review.status == ReviewStatus.APPROVED)
            .group_by(Review.product_id)
        )
        return {
            pid: (round(float(avg), 1), int(n))
            for pid, avg, n in (await self.session.execute(stmt)).all()
        }

    async def rating_by_service(self) -> dict[str, tuple[float, int]]:
        stmt = (
            select(Product.service, func.avg(Review.rating), func.count())
            .join(Product, Product.id == Review.product_id)
            .where(Review.status == ReviewStatus.APPROVED)
            .group_by(Product.service)
        )
        return {
            svc: (round(float(avg), 1), int(n))
            for svc, avg, n in (await self.session.execute(stmt)).all()
        }
