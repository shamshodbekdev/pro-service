"""Catalog queries shared by the bot and the Mini App."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from sqlalchemy import Select, func, or_, select

from pro_service.core.exceptions import NotFoundError
from pro_service.db.models import Category, Product
from pro_service.db.uow import UnitOfWork, UowFactory
from pro_service.domain.enums import DeliveryType
from pro_service.services.settings import SettingsService


class ProductSort(StrEnum):
    POSITION = "position"
    POPULAR = "popular"
    NEW = "new"
    PRICE_ASC = "price_asc"
    PRICE_DESC = "price_desc"


@dataclass(frozen=True, slots=True)
class CategoryView:
    category: Category
    product_count: int


@dataclass(frozen=True, slots=True)
class ProductView:
    product: Product
    stock: int
    rating: float | None
    reviews: int

    @property
    def on_demand(self) -> bool:
        """Bought from Bitrefill or fulfilled by an admin: no stock items to count."""
        return self.product.delivery_type is not DeliveryType.STOCK

    @property
    def unavailable(self) -> bool:
        """The provider does not sell it right now (temporarily off sale)."""
        return not self.product.provider_available

    @property
    def in_stock(self) -> bool:
        return not self.unavailable and (self.on_demand or self.stock > 0)


@dataclass(frozen=True, slots=True)
class Page[T]:
    items: list[T]
    total: int
    page: int
    per_page: int

    @property
    def pages(self) -> int:
        return max(1, -(-self.total // self.per_page))

    @property
    def has_next(self) -> bool:
        return self.page < self.pages

    @property
    def has_prev(self) -> bool:
        return self.page > 1


class CatalogService:
    def __init__(self, uow: UowFactory, runtime: SettingsService | None = None) -> None:
        self._runtime = runtime
        self._uow = uow

    async def categories(self) -> list[CategoryView]:
        async with self._uow() as uow:
            cats = await uow.categories.list()
            counts = await uow.categories.product_counts()
        return [CategoryView(c, counts.get(c.id, 0)) for c in cats if counts.get(c.id, 0) > 0]

    async def category(self, category_id: int) -> Category:
        async with self._uow() as uow:
            cat = await uow.categories.get(category_id)
        if cat is None or not cat.is_active:
            raise NotFoundError()
        return cat

    async def products(
        self,
        *,
        category_id: int | None = None,
        query: str | None = None,
        sort: ProductSort = ProductSort.POSITION,
        popular_only: bool = False,
        service: str | None = None,
        page: int = 1,
        per_page: int = 8,
    ) -> Page[ProductView]:
        page = max(1, page)
        stmt: Select[Product] = (
            select(Product)
            .join(Category, Category.id == Product.category_id)
            .where(Product.is_active.is_(True), Category.is_active.is_(True))
        )
        if self._runtime is not None and (await self._runtime.get()).unavailable_hidden:
            stmt = stmt.where(Product.provider_available.is_(True))
        if category_id is not None:
            stmt = stmt.where(Product.category_id == category_id)
        if popular_only:
            stmt = stmt.where(Product.is_popular.is_(True))
        if service:
            stmt = stmt.where(Product.service == service)
        if query:
            like = f"%{query.strip()}%"
            stmt = stmt.where(
                or_(
                    Product.name["uz"].astext.ilike(like),
                    Product.name["ru"].astext.ilike(like),
                    Product.name["en"].astext.ilike(like),
                    Product.service.ilike(like),
                    func.array_to_string(Product.tags, " ").ilike(like),
                )
            )
        order = {
            ProductSort.POSITION: (Category.position, Product.position, Product.id),
            ProductSort.POPULAR: (Product.sold_count.desc(), Product.position),
            ProductSort.NEW: (Product.created_at.desc(), Product.id.desc()),
            ProductSort.PRICE_ASC: (Product.price_tiyin, Product.id),
            ProductSort.PRICE_DESC: (Product.price_tiyin.desc(), Product.id),
        }[sort]
        async with self._uow() as uow:
            total = (
                await uow.session.execute(select(func.count()).select_from(stmt.subquery()))
            ).scalar_one()
            rows = (
                (
                    await uow.session.execute(
                        stmt.order_by(*order).limit(per_page).offset((page - 1) * per_page)
                    )
                )
                .scalars()
                .all()
            )
            views = await self._views(uow, rows)
        return Page(views, int(total), page, per_page)

    async def product(self, product_id: int, *, include_inactive: bool = False) -> ProductView:
        async with self._uow() as uow:
            product = await uow.products.get(product_id)
            if product is None or (not include_inactive and not product.is_active):
                raise NotFoundError("product_inactive")
            return (await self._views(uow, [product]))[0]

    async def services(self) -> list[tuple[str, int]]:
        """Distinct active service keys with product counts, in catalog order."""
        stmt = (
            select(Product.service, func.count(), func.min(Product.position))
            .where(Product.is_active.is_(True))
            .group_by(Product.service)
            .order_by(func.min(Product.position))
        )
        async with self._uow() as uow:
            rows = (await uow.session.execute(stmt)).all()
        return [(svc, int(n)) for svc, n, _ in rows]

    @staticmethod
    async def _views(uow: UnitOfWork, products: Sequence[Product]) -> list[ProductView]:
        ids = [p.id for p in products]
        stock = await uow.products.stock_counts(ids)
        ratings = await uow.reviews.rating_by_product()
        return [
            ProductView(
                product=p,
                stock=stock.get(p.id, 0),
                rating=ratings[p.id][0] if p.id in ratings else None,
                reviews=ratings[p.id][1] if p.id in ratings else 0,
            )
            for p in products
        ]
