from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import func, select

from pro_service.db.models import Category, Product, StockItem
from pro_service.db.repositories.base import Repository
from pro_service.domain.enums import DeliveryType, StockStatus


class CategoryRepository(Repository[Category]):
    model = Category

    async def list(self, *, active_only: bool = True) -> Sequence[Category]:
        stmt = select(Category).order_by(Category.position, Category.id)
        if active_only:
            stmt = stmt.where(Category.is_active.is_(True))
        return (await self.session.execute(stmt)).scalars().all()

    async def product_counts(self) -> dict[int, int]:
        stmt = (
            select(Product.category_id, func.count())
            .where(Product.is_active.is_(True))
            .group_by(Product.category_id)
        )
        return {cid: int(n) for cid, n in (await self.session.execute(stmt)).all()}

    async def get_by_slug(self, slug: str) -> Category | None:
        stmt = select(Category).where(Category.slug == slug)
        return (await self.session.execute(stmt)).scalar_one_or_none()


class ProductRepository(Repository[Product]):
    model = Product

    async def get_by_slug(self, slug: str) -> Product | None:
        stmt = select(Product).where(Product.slug == slug)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def stock_counts(self, product_ids: Sequence[int] | None = None) -> dict[int, int]:
        stmt = (
            select(StockItem.product_id, func.count())
            .where(StockItem.status == StockStatus.AVAILABLE)
            .group_by(StockItem.product_id)
        )
        if product_ids is not None:
            stmt = stmt.where(StockItem.product_id.in_(product_ids))
        return {pid: int(n) for pid, n in (await self.session.execute(stmt)).all()}

    async def all_for_pricing(self, *, for_update: bool = False) -> Sequence[Product]:
        """Every product (active or not) in catalog order, with its category."""
        stmt = select(Product).order_by(Product.category_id, Product.position, Product.id)
        if for_update:
            stmt = stmt.with_for_update(of=Product)
        return (await self.session.execute(stmt)).unique().scalars().all()

    async def bitrefill_linked(self) -> Sequence[Product]:
        stmt = (
            select(Product)
            .where(
                Product.delivery_type == DeliveryType.BITREFILL,
                Product.bitrefill_product_id.is_not(None),
            )
            .order_by(Product.id)
        )
        return (await self.session.execute(stmt)).unique().scalars().all()
