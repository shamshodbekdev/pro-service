"""Admin back office: statistics, order handling, catalog, users, marketing, audit.

Every state-changing method takes the acting ``admin_id`` and writes an ``audit_log``
row in the same transaction, so the history can't drift from the data.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Date, and_, case, cast, func, or_, select

from pro_service.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from pro_service.core.security import SecretBox
from pro_service.db.base import utcnow
from pro_service.db.models import (
    Admin,
    AuditLog,
    Banner,
    BitrefillPurchase,
    Broadcast,
    Category,
    EmojiEntry,
    Order,
    Payment,
    PriceChange,
    Product,
    PromoCode,
    Receipt,
    Review,
    StockItem,
    SupportTicket,
    User,
)
from pro_service.db.uow import UnitOfWork, UowFactory
from pro_service.domain.enums import (
    PAID_STATUSES,
    AdminRole,
    BroadcastAudience,
    BroadcastStatus,
    DeliveryType,
    HumoTxStatus,
    OrderStatus,
    PriceMode,
    PromoKind,
    ReceiptStatus,
    ReviewStatus,
    StockStatus,
    TicketStatus,
)
from pro_service.services.catalog import Page
from pro_service.services.checkout import CheckoutService

PAID = PAID_STATUSES


# --------------------------------------------------------------------------- results


@dataclass(slots=True)
class DayPoint:
    day: str
    orders: int
    revenue: int


@dataclass(slots=True)
class TopProduct:
    product_id: int
    name: dict[str, str]
    service: str
    orders: int
    revenue: int


@dataclass(slots=True)
class LowStock:
    product_id: int
    name: dict[str, str]
    service: str
    stock: int
    threshold: int


@dataclass(slots=True)
class Dashboard:
    users_total: int
    users_registered: int
    users_today: int
    users_week: int
    revenue_today: int
    revenue_week: int
    revenue_month: int
    orders_today: int
    orders_week: int
    orders_month: int
    pending_orders: int
    manual_delivery: int
    pending_review: int
    needs_attention: int
    delivering: int
    open_tickets: int
    pending_reviews: int
    days: list[DayPoint]
    top_products: list[TopProduct]
    low_stock: list[LowStock]


@dataclass(slots=True)
class UserDetail:
    user: User
    role: AdminRole | None
    orders: int
    spent: int
    active_subscriptions: int
    recent_orders: list[Order]


@dataclass(slots=True)
class AdminProduct:
    product: Product
    stock: int


@dataclass(slots=True)
class ProductChanges:
    category_id: int | None = None
    service: str | None = None
    name: dict[str, str] | None = None
    short_description: dict[str, str] | None = None
    description: dict[str, str] | None = None
    duration_days: int | None = None
    price: int | None = None
    old_price: int | None = None
    clear_old_price: bool = False
    is_active: bool | None = None
    is_popular: bool | None = None
    auto_renew_available: bool | None = None
    position: int | None = None
    low_stock_threshold: int | None = None
    custom_emoji_id: str | None = None
    emoji: str | None = None
    delivery_type: DeliveryType | None = None
    # Bitrefill link: send all of them together (an empty product id unlinks).
    bitrefill_product_id: str | None = None
    bitrefill_package_id: str | None = None
    bitrefill_value: str | None = None
    bitrefill_name: str | None = None
    bitrefill_cost: str | None = None
    bitrefill_currency: str | None = None

    def apply(self, product: Product) -> dict[str, Any]:
        changed: dict[str, Any] = {}
        simple = {
            "category_id": self.category_id,
            "service": self.service,
            "name": self.name,
            "short_description": self.short_description,
            "description": self.description,
            "duration_days": self.duration_days,
            "price_tiyin": self.price,
            "old_price_tiyin": self.old_price,
            "is_active": self.is_active,
            "is_popular": self.is_popular,
            "auto_renew_available": self.auto_renew_available,
            "position": self.position,
            "low_stock_threshold": self.low_stock_threshold,
            "emoji": self.emoji,
        }
        for attr, value in simple.items():
            if value is not None and getattr(product, attr) != value:
                setattr(product, attr, value)
                changed[attr] = value
        if self.clear_old_price and product.old_price_tiyin is not None:
            product.old_price_tiyin = None
            changed["old_price_tiyin"] = None
        if "price_tiyin" in changed:
            # A price typed in the product editor is a manual price (pricing engine).
            product.price_mode = PriceMode.MANUAL
            product.unprofitable_since = None
        if self.custom_emoji_id is not None:
            value = self.custom_emoji_id.strip() or None
            if product.custom_emoji_id != value:
                product.custom_emoji_id = value
                changed["custom_emoji_id"] = value
        if self.bitrefill_product_id is not None:
            linked = self.bitrefill_product_id.strip() or None
            link = {
                "bitrefill_product_id": linked,
                "bitrefill_package_id": (self.bitrefill_package_id or "").strip() or None,
                "bitrefill_value": (self.bitrefill_value or "").strip() or None,
                "bitrefill_name": (self.bitrefill_name or "").strip()[:160] or None,
                "bitrefill_cost": (self.bitrefill_cost or "").strip()[:32] or None,
                "bitrefill_currency": (self.bitrefill_currency or "").strip()[:8] or None,
            }
            if linked is None:
                link = dict.fromkeys(link)
            elif not (link["bitrefill_package_id"] or link["bitrefill_value"]):
                raise ValidationError("bitrefill_package_required")
            for attr, value in link.items():
                if getattr(product, attr) != value:
                    setattr(product, attr, value)
                    changed[attr] = value
        if self.delivery_type is not None and product.delivery_type is not self.delivery_type:
            product.delivery_type = self.delivery_type
            changed["delivery_type"] = self.delivery_type.value
        if product.delivery_type is DeliveryType.BITREFILL and not product.bitrefill_product_id:
            raise ValidationError("bitrefill_not_linked")
        return changed


@dataclass(slots=True)
class PromoInput:
    code: str
    kind: PromoKind
    value: int
    max_uses: int | None = None
    per_user_limit: int = 1
    min_order: int = 0
    expires_at: datetime | None = None
    is_active: bool = True
    product_ids: list[int] = field(default_factory=list)


@dataclass(slots=True)
class BannerInput:
    title: dict[str, str]
    subtitle: dict[str, str]
    gradient: str
    product_id: int | None = None
    link: str | None = None
    position: int = 0
    is_active: bool = True


@dataclass(slots=True)
class BroadcastInput:
    text: str
    audience: BroadcastAudience = BroadcastAudience.ALL
    language: str | None = None
    buttons: list[dict[str, str]] = field(default_factory=list)


# --------------------------------------------------------------------------- service


def _since(now: datetime, days: int) -> datetime:
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return start - timedelta(days=days - 1)


def _like(query: str) -> str:
    escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


@dataclass
class AdminService:
    uow: UowFactory
    checkout: CheckoutService
    box: SecretBox
    super_admin_ids: frozenset[int]
    clock: Any = utcnow

    # ------------------------------------------------------------------ dashboard

    async def dashboard(self, *, days: int = 14) -> Dashboard:
        now = self.clock()
        today, week, month = _since(now, 1), _since(now, 7), _since(now, 30)
        async with self.uow() as uow:
            s = uow.session
            users = (
                await s.execute(
                    select(
                        func.count(),
                        func.count(User.registered_at),
                        func.count().filter(User.created_at >= today),
                        func.count().filter(User.created_at >= week),
                    ).select_from(User)
                )
            ).one()
            paid = Order.status.in_(PAID)

            def window(since: datetime) -> tuple[Any, Any]:
                in_window = and_(paid, Order.paid_at >= since)
                return (
                    func.count().filter(in_window),
                    func.coalesce(func.sum(Order.total_tiyin).filter(in_window), 0),
                )

            totals = (
                await s.execute(
                    select(*window(today), *window(week), *window(month)).select_from(Order)
                )
            ).one()
            pending = (
                await s.execute(
                    select(
                        func.count().filter(Order.status == OrderStatus.AWAITING_PAYMENT),
                        func.count().filter(Order.status == OrderStatus.PAID),
                        func.count().filter(Order.status == OrderStatus.PENDING_REVIEW),
                        func.count().filter(Order.status == OrderStatus.NEEDS_ATTENTION),
                        func.count().filter(Order.status == OrderStatus.DELIVERING),
                    ).select_from(Order)
                )
            ).one()
            open_tickets = (
                await s.execute(
                    select(func.count())
                    .select_from(SupportTicket)
                    .where(SupportTicket.status == TicketStatus.OPEN)
                )
            ).scalar_one()
            pending_reviews = (
                await s.execute(
                    select(func.count())
                    .select_from(Review)
                    .where(Review.status == ReviewStatus.PENDING)
                )
            ).scalar_one()

            day = cast(Order.paid_at, Date)
            start = _since(now, days)
            rows = (
                await s.execute(
                    select(day, func.count(), func.sum(Order.total_tiyin))
                    .where(paid, Order.paid_at >= start)
                    .group_by(day)
                )
            ).all()
            by_day = {r[0].isoformat(): (int(r[1]), int(r[2] or 0)) for r in rows}
            series = []
            for i in range(days):
                key = (start + timedelta(days=i)).date().isoformat()
                count, revenue = by_day.get(key, (0, 0))
                series.append(DayPoint(key, count, revenue))

            top_rows = (
                await s.execute(
                    select(
                        Product.id,
                        Product.name,
                        Product.service,
                        func.count(Order.id),
                        func.sum(Order.total_tiyin),
                    )
                    .join(Order, Order.product_id == Product.id)
                    .where(paid, Order.paid_at >= month)
                    .group_by(Product.id)
                    .order_by(func.sum(Order.total_tiyin).desc())
                    .limit(5)
                )
            ).all()
            top = [TopProduct(r[0], r[1], r[2], int(r[3]), int(r[4] or 0)) for r in top_rows]

            stock = await uow.products.stock_counts()
            products = (
                (await s.execute(select(Product).where(Product.is_active.is_(True))))
                .scalars()
                .all()
            )
            low = sorted(
                (
                    LowStock(p.id, p.name, p.service, stock.get(p.id, 0), p.low_stock_threshold)
                    for p in products
                    if stock.get(p.id, 0) <= p.low_stock_threshold
                ),
                key=lambda item: item.stock,
            )
        return Dashboard(
            users_total=users[0],
            users_registered=users[1],
            users_today=users[2],
            users_week=users[3],
            orders_today=totals[0],
            revenue_today=int(totals[1]),
            orders_week=totals[2],
            revenue_week=int(totals[3]),
            orders_month=totals[4],
            revenue_month=int(totals[5]),
            pending_orders=pending[0],
            manual_delivery=pending[1],
            pending_review=pending[2],
            needs_attention=pending[3],
            delivering=pending[4],
            open_tickets=open_tickets,
            pending_reviews=pending_reviews,
            days=series,
            top_products=top,
            low_stock=low[:10],
        )

    # ------------------------------------------------------------------ orders

    async def orders(
        self,
        *,
        status: OrderStatus | None = None,
        query: str | None = None,
        user_id: int | None = None,
        page: int = 1,
        per_page: int = 20,
    ) -> Page[Order]:
        page = max(1, page)
        conditions: list[Any] = []
        if status is not None:
            conditions.append(Order.status == status)
        if user_id is not None:
            conditions.append(Order.user_id == user_id)
        if query:
            q = query.strip().upper().removeprefix("BOT-").removeprefix("#")
            if q.isdigit():
                conditions.append(or_(Order.id == int(q), Order.user_id == int(q)))
            else:
                like = _like(query.strip().lstrip("@"))
                conditions.append(
                    Order.user_id.in_(
                        select(User.id).where(
                            or_(User.username.ilike(like), User.full_name.ilike(like))
                        )
                    )
                )
        async with self.uow() as uow:
            s = uow.session
            total = (
                await s.execute(select(func.count()).select_from(Order).where(*conditions))
            ).scalar_one()
            items = (
                (
                    await s.execute(
                        select(Order)
                        .where(*conditions)
                        .order_by(Order.id.desc())
                        .limit(per_page)
                        .offset((page - 1) * per_page)
                    )
                )
                .unique()
                .scalars()
                .all()
            )
        return Page(list(items), total, page, per_page)

    async def payments(
        self,
        *,
        status: str = "pending",
        query: str | None = None,
        page: int = 1,
        per_page: int = 20,
    ) -> Page[Receipt]:
        """Receipts: the review queue (``pending``, oldest first) or the history."""
        page = max(1, page)
        conditions: list[Any] = []
        order_by: Any = Receipt.id.desc()
        if status == "pending":
            conditions.append(Receipt.status == ReceiptStatus.PENDING)
            order_by = Receipt.id.asc()
        elif status in ("approved", "rejected"):
            conditions.append(Receipt.status == ReceiptStatus(status))
        else:
            conditions.append(Receipt.status != ReceiptStatus.PENDING)
        if query:
            q = query.strip().upper().removeprefix("BOT-").removeprefix("#")
            if q.isdigit():
                conditions.append(or_(Receipt.order_id == int(q), Receipt.user_id == int(q)))
        async with self.uow() as uow:
            s = uow.session
            total = (
                await s.execute(select(func.count()).select_from(Receipt).where(*conditions))
            ).scalar_one()
            items = (
                (
                    await s.execute(
                        select(Receipt)
                        .where(*conditions)
                        .order_by(order_by)
                        .limit(per_page)
                        .offset((page - 1) * per_page)
                    )
                )
                .unique()
                .scalars()
                .all()
            )
        return Page(list(items), total, page, per_page)

    async def counters(self) -> dict[str, int]:
        """Badge numbers for the admin menu."""
        async with self.uow() as uow:
            s = uow.session
            row = (
                await s.execute(
                    select(
                        func.count().filter(Order.status == OrderStatus.PENDING_REVIEW),
                        func.count().filter(Order.status == OrderStatus.NEEDS_ATTENTION),
                        func.count().filter(Order.status == OrderStatus.PAID),
                    ).select_from(Order)
                )
            ).one()
            tickets = (
                await s.execute(
                    select(func.count())
                    .select_from(SupportTicket)
                    .where(SupportTicket.status == TicketStatus.OPEN)
                )
            ).scalar_one()
            unmatched = await uow.humo_tx.count(HumoTxStatus.UNMATCHED)
            unprofitable = (
                await s.execute(
                    select(func.count())
                    .select_from(Product)
                    .where(Product.unprofitable_since.is_not(None), Product.is_active.is_(True))
                )
            ).scalar_one()
        return {
            "pending_review": int(row[0]),
            "needs_attention": int(row[1]),
            "manual_delivery": int(row[2]),
            "open_tickets": int(tickets),
            "humo_unmatched": int(unmatched),
            "unprofitable": int(unprofitable),
        }

    async def order_extras(self, order_id: int) -> tuple[list[Receipt], BitrefillPurchase | None]:
        async with self.uow() as uow:
            receipts = list(await uow.receipts.for_order(order_id))
            purchase = await uow.purchases.for_order(order_id)
        return receipts, purchase

    async def order_brief(self, order_id: int) -> Order:
        async with self.uow() as uow:
            order = await uow.orders.get(order_id)
        if order is None:
            raise NotFoundError()
        return order

    async def order(self, order_id: int) -> tuple[Order, list[Payment]]:
        async with self.uow() as uow:
            order = await uow.orders.get(order_id)
            if order is None:
                raise NotFoundError()
            payments = (
                (
                    await uow.session.execute(
                        select(Payment).where(Payment.order_id == order_id).order_by(Payment.id)
                    )
                )
                .scalars()
                .all()
            )
        return order, list(payments)

    async def cancel_order(self, order_id: int, *, admin_id: int) -> Order:
        async with self.uow() as uow:
            order = await self._locked(uow, order_id)
            if order.status not in (OrderStatus.AWAITING_PAYMENT, OrderStatus.REJECTED):
                raise ConflictError("order_not_payable")
            order.status = OrderStatus.CANCELLED
            order.cancelled_at = self.clock()
            await uow.stock.release(order.id)
            uow.audit.record(admin_id, "order.cancel", "order", order.id)
            await uow.commit()
        return order

    async def set_note(self, order_id: int, note: str, *, admin_id: int) -> Order:
        async with self.uow() as uow:
            order = await self._locked(uow, order_id)
            order.admin_note = note.strip() or None
            uow.audit.record(admin_id, "order.note", "order", order.id)
            await uow.commit()
        return order

    @staticmethod
    async def _locked(uow: UnitOfWork, order_id: int) -> Order:
        order = await uow.orders.lock(order_id)
        if order is None:
            raise NotFoundError()
        return order

    # ------------------------------------------------------------------ catalog

    async def products(self) -> list[AdminProduct]:
        async with self.uow() as uow:
            items = (
                (await uow.session.execute(select(Product).order_by(Product.position, Product.id)))
                .unique()
                .scalars()
                .all()
            )
            stock = await uow.products.stock_counts()
        return [AdminProduct(p, stock.get(p.id, 0)) for p in items]

    async def product(self, product_id: int) -> AdminProduct:
        async with self.uow() as uow:
            product = await uow.products.get(product_id)
            if product is None:
                raise NotFoundError()
            stock = (await uow.products.stock_counts([product_id])).get(product_id, 0)
        return AdminProduct(product, stock)

    async def update_product(
        self, product_id: int, changes: ProductChanges, *, admin_id: int
    ) -> AdminProduct:
        async with self.uow() as uow:
            product = await uow.products.get(product_id, for_update=True)
            if product is None:
                raise NotFoundError()
            if (
                changes.category_id is not None
                and await uow.categories.get(changes.category_id) is None
            ):
                raise ValidationError()
            old_price = product.price_tiyin
            changed = changes.apply(product)
            if "price_tiyin" in changed:
                product.price_updated_at = utcnow()
                uow.price_changes.add(
                    PriceChange(
                        product_id=product.id,
                        reason="admin",
                        admin_id=admin_id,
                        old_price_tiyin=old_price,
                        price_tiyin=product.price_tiyin,
                        mode=PriceMode.MANUAL.value,
                    )
                )
            if changed:
                uow.audit.record(admin_id, "product.update", "product", product.id, changed)
                await uow.commit()
        return await self.product(product_id)

    async def create_product(
        self, slug: str, changes: ProductChanges, *, admin_id: int
    ) -> AdminProduct:
        if not (
            changes.category_id
            and changes.service
            and changes.name
            and changes.duration_days
            and changes.price is not None
        ):
            raise ValidationError()
        async with self.uow() as uow:
            if await uow.products.get_by_slug(slug) is not None:
                raise ConflictError("slug_taken")
            if await uow.categories.get(changes.category_id) is None:
                raise ValidationError()
            product = Product(
                slug=slug,
                category_id=changes.category_id,
                service=changes.service,
                name=changes.name,
                duration_days=changes.duration_days,
                price_tiyin=changes.price,
                short_description={},
                description={},
            )
            changes.apply(product)
            uow.products.add(product)
            await uow.flush()
            uow.audit.record(admin_id, "product.create", "product", product.id, {"slug": slug})
            await uow.commit()
            product_id = product.id
        return await self.product(product_id)

    async def add_stock(
        self, product_id: int, lines: Sequence[str], *, admin_id: int
    ) -> tuple[int, int]:
        """Add credentials, one per item. Returns (added, duplicates skipped)."""
        cleaned = [line.strip() for line in lines if line.strip()]
        if not cleaned:
            raise ValidationError()
        async with self.uow() as uow:
            if await uow.products.get(product_id) is None:
                raise NotFoundError()
            hashes = {hashlib.sha256(c.encode()).hexdigest(): c for c in cleaned}
            existing = set(
                (
                    await uow.session.execute(
                        select(StockItem.payload_hash).where(
                            StockItem.product_id == product_id,
                            StockItem.payload_hash.in_(list(hashes)),
                        )
                    )
                )
                .scalars()
                .all()
            )
            added = 0
            for digest, payload in hashes.items():
                if digest in existing:
                    continue
                uow.stock.add(
                    StockItem(
                        product_id=product_id,
                        payload_enc=self.box.encrypt(payload),
                        payload_hash=digest,
                        status=StockStatus.AVAILABLE,
                        added_by=admin_id,
                    )
                )
                added += 1
            uow.audit.record(admin_id, "stock.add", "product", product_id, {"added": added})
            await uow.commit()
        return added, len(cleaned) - added

    async def categories(self) -> list[tuple[Category, int]]:
        async with self.uow() as uow:
            cats = await uow.categories.list(active_only=False)
            counts = await uow.categories.product_counts()
        return [(c, counts.get(c.id, 0)) for c in cats]

    async def update_category(
        self,
        category_id: int,
        *,
        admin_id: int,
        name: dict[str, str] | None = None,
        is_active: bool | None = None,
        position: int | None = None,
        custom_emoji_id: str | None = None,
    ) -> Category:
        async with self.uow() as uow:
            cat = await uow.categories.get(category_id, for_update=True)
            if cat is None:
                raise NotFoundError()
            changed: dict[str, Any] = {}
            if name is not None:
                cat.name = changed["name"] = name
            if is_active is not None:
                cat.is_active = changed["is_active"] = is_active
            if position is not None:
                cat.position = changed["position"] = position
            if custom_emoji_id is not None:
                cat.custom_emoji_id = changed["custom_emoji_id"] = custom_emoji_id.strip() or None
            uow.audit.record(admin_id, "category.update", "category", cat.id, changed)
            await uow.commit()
        return cat

    # ------------------------------------------------------------------ users

    async def users(
        self, query: str | None, *, page: int = 1, per_page: int = 20, banned: bool | None = None
    ) -> Page[User]:
        page = max(1, page)
        conditions: list[Any] = []
        if banned is not None:
            conditions.append(User.is_banned.is_(banned))
        if query:
            q = query.strip().lstrip("@")
            like = _like(q)
            match: list[Any] = [
                User.username.ilike(like),
                User.full_name.ilike(like),
                User.phone.ilike(like),
            ]
            if q.isdigit():
                match.append(User.id == int(q))
            conditions.append(or_(*match))
        async with self.uow() as uow:
            s = uow.session
            total = (
                await s.execute(select(func.count()).select_from(User).where(*conditions))
            ).scalar_one()
            items = (
                (
                    await s.execute(
                        select(User)
                        .where(*conditions)
                        .order_by(User.created_at.desc())
                        .limit(per_page)
                        .offset((page - 1) * per_page)
                    )
                )
                .scalars()
                .all()
            )
        return Page(list(items), total, page, per_page)

    async def user(self, user_id: int) -> UserDetail:
        now = self.clock()
        async with self.uow() as uow:
            user = await uow.users.get(user_id)
            if user is None:
                raise NotFoundError()
            orders, spent = await uow.orders.user_stats(user_id)
            subs = await uow.subscriptions.count_active(user_id, now)
            recent, _ = await uow.orders.list_for_user(user_id, statuses=None, limit=10, offset=0)
            admin = await uow.admins.get(user_id)
        role = AdminRole.SUPER_ADMIN if user_id in self.super_admin_ids else None
        if role is None and admin is not None:
            role = admin.role
        return UserDetail(user, role, orders, spent, subs, list(recent))

    async def set_banned(self, user_id: int, banned: bool, *, admin_id: int) -> User:
        if user_id in self.super_admin_ids or user_id == admin_id:
            raise ForbiddenError()
        async with self.uow() as uow:
            user = await uow.users.get(user_id, for_update=True)
            if user is None:
                raise NotFoundError()
            user.is_banned = banned
            uow.audit.record(admin_id, "user.ban" if banned else "user.unban", "user", user_id)
            await uow.commit()
        return user

    async def adjust_points(self, user_id: int, delta: int, note: str, *, admin_id: int) -> User:
        from pro_service.db.models import ReferralEvent
        from pro_service.domain.enums import ReferralKind

        if delta == 0:
            raise ValidationError()
        async with self.uow() as uow:
            user = await uow.users.get(user_id, for_update=True)
            if user is None:
                raise NotFoundError()
            user.points = max(0, user.points + delta)
            uow.session.add(
                ReferralEvent(
                    referrer_id=user_id,
                    kind=ReferralKind.ADJUSTMENT,
                    points=delta,
                    note=note[:255] or None,
                    created_by=admin_id,
                )
            )
            uow.audit.record(admin_id, "user.points", "user", user_id, {"delta": delta})
            await uow.commit()
        return user

    # ------------------------------------------------------------------ admins

    async def admins(self) -> list[tuple[int, AdminRole, User | None]]:
        async with self.uow() as uow:
            rows = await uow.admins.list()
            supers = [(uid, await uow.users.get(uid)) for uid in sorted(self.super_admin_ids)]
        result: list[tuple[int, AdminRole, User | None]] = [
            (uid, AdminRole.SUPER_ADMIN, user) for uid, user in supers
        ]
        result += [
            (a.user_id, a.role, a.user) for a in rows if a.user_id not in self.super_admin_ids
        ]
        return result

    async def set_admin(self, user_id: int, role: AdminRole | None, *, admin_id: int) -> None:
        if user_id in self.super_admin_ids:
            raise ForbiddenError()
        if role is AdminRole.SUPER_ADMIN:
            raise ValidationError()
        async with self.uow() as uow:
            if await uow.users.get(user_id) is None:
                raise NotFoundError("user_not_found")
            existing = await uow.admins.get(user_id)
            if role is None:
                if existing is not None:
                    await uow.admins.delete(existing)
            elif existing is None:
                uow.admins.add(Admin(user_id=user_id, role=role, added_by=admin_id))
            else:
                existing.role = role
            uow.audit.record(
                admin_id, "admin.set", "user", user_id, {"role": role.value if role else None}
            )
            await uow.commit()

    # ------------------------------------------------------------------ promo codes

    async def promos(self) -> list[PromoCode]:
        async with self.uow() as uow:
            return list(
                (await uow.session.execute(select(PromoCode).order_by(PromoCode.id.desc())))
                .scalars()
                .all()
            )

    async def save_promo(
        self, data: PromoInput, *, admin_id: int, promo_id: int | None = None
    ) -> PromoCode:
        code = data.code.strip().upper()
        if not code or len(code) > 32 or not code.replace("_", "").replace("-", "").isalnum():
            raise ValidationError("promo_code_format")
        if data.value <= 0 or (data.kind is PromoKind.PERCENT and data.value > 100):
            raise ValidationError("promo_value")
        async with self.uow() as uow:
            other = await uow.promo.by_code(code)
            if other is not None and other.id != promo_id:
                raise ConflictError("promo_exists")
            if promo_id is None:
                promo = PromoCode(code=code, kind=data.kind, value=data.value, created_by=admin_id)
                uow.promo.add(promo)
            else:
                found = await uow.promo.get(promo_id, for_update=True)
                if found is None:
                    raise NotFoundError()
                promo = found
            promo.code = code
            promo.kind = data.kind
            promo.value = data.value
            promo.max_uses = data.max_uses
            promo.per_user_limit = max(1, data.per_user_limit)
            promo.min_order_tiyin = max(0, data.min_order)
            promo.expires_at = data.expires_at
            promo.is_active = data.is_active
            products = []
            for pid in data.product_ids:
                product = await uow.products.get(pid)
                if product is not None:
                    products.append(product)
            promo.products = products
            await uow.flush()
            uow.audit.record(
                admin_id, "promo.save", "promo", promo.id, {"code": code, "new": promo_id is None}
            )
            await uow.commit()
        return promo

    # ------------------------------------------------------------------ banners

    async def banners(self) -> list[Banner]:
        async with self.uow() as uow:
            return list(
                (await uow.session.execute(select(Banner).order_by(Banner.position, Banner.id)))
                .scalars()
                .all()
            )

    async def save_banner(
        self, data: BannerInput, *, admin_id: int, banner_id: int | None = None
    ) -> Banner:
        async with self.uow() as uow:
            if banner_id is None:
                banner = Banner(title=data.title)
                uow.banners.add(banner)
            else:
                found = await uow.banners.get(banner_id, for_update=True)
                if found is None:
                    raise NotFoundError()
                banner = found
            banner.title = data.title
            banner.subtitle = data.subtitle
            banner.gradient = data.gradient
            banner.product_id = data.product_id
            banner.link = data.link
            banner.position = data.position
            banner.is_active = data.is_active
            await uow.flush()
            uow.audit.record(admin_id, "banner.save", "banner", banner.id)
            await uow.commit()
        return banner

    async def delete_banner(self, banner_id: int, *, admin_id: int) -> None:
        async with self.uow() as uow:
            banner = await uow.banners.get(banner_id)
            if banner is None:
                raise NotFoundError()
            await uow.banners.delete(banner)
            uow.audit.record(admin_id, "banner.delete", "banner", banner_id)
            await uow.commit()

    # ------------------------------------------------------------------ reviews & tickets

    async def reviews(self, status: ReviewStatus | None, *, page: int = 1) -> Page[Review]:
        per_page = 20
        conditions = [Review.status == status] if status else []
        async with self.uow() as uow:
            s = uow.session
            total = (
                await s.execute(select(func.count()).select_from(Review).where(*conditions))
            ).scalar_one()
            items = (
                (
                    await s.execute(
                        select(Review)
                        .where(*conditions)
                        .order_by(Review.id.desc())
                        .limit(per_page)
                        .offset((max(1, page) - 1) * per_page)
                    )
                )
                .unique()
                .scalars()
                .all()
            )
        return Page(list(items), total, page, per_page)

    async def review(self, review_id: int) -> Review:
        async with self.uow() as uow:
            review = await uow.reviews.get(review_id)
            if review is None:
                raise NotFoundError()
            return review

    async def tickets(self, status: TicketStatus | None, *, page: int = 1) -> Page[SupportTicket]:
        per_page = 20
        conditions = [SupportTicket.status == status] if status else []
        open_first = case((SupportTicket.status == TicketStatus.OPEN, 0), else_=1)
        async with self.uow() as uow:
            s = uow.session
            total = (
                await s.execute(select(func.count()).select_from(SupportTicket).where(*conditions))
            ).scalar_one()
            items = (
                (
                    await s.execute(
                        select(SupportTicket)
                        .where(*conditions)
                        .order_by(open_first, SupportTicket.last_message_at.desc())
                        .limit(per_page)
                        .offset((max(1, page) - 1) * per_page)
                    )
                )
                .unique()
                .scalars()
                .all()
            )
        return Page(list(items), total, page, per_page)

    # ------------------------------------------------------------------ emoji registry

    async def emoji_entries(self) -> list[EmojiEntry]:
        async with self.uow() as uow:
            return list(await uow.emoji.all())

    async def update_emoji(
        self, key: str, *, custom_emoji_id: str | None, fallback: str | None, admin_id: int
    ) -> EmojiEntry:
        cid = (custom_emoji_id or "").strip() or None
        if cid is not None and not cid.isdigit():
            raise ValidationError("emoji_id_format")
        async with self.uow() as uow:
            entry = await uow.emoji.get(key, for_update=True)
            if entry is None:
                raise NotFoundError()
            entry.custom_emoji_id = cid
            if fallback is not None and fallback.strip():
                entry.fallback = fallback.strip()[:16]
            uow.audit.record(admin_id, "emoji.update", "emoji", key, {"custom_emoji_id": cid})
            await uow.commit()
        return entry

    # ------------------------------------------------------------------ broadcasts

    async def broadcasts(self) -> list[Broadcast]:
        async with self.uow() as uow:
            return list(
                (
                    await uow.session.execute(
                        select(Broadcast).order_by(Broadcast.id.desc()).limit(30)
                    )
                )
                .scalars()
                .all()
            )

    async def audience_size(self, audience: BroadcastAudience, language: str | None) -> int:
        async with self.uow() as uow:
            return (
                await uow.session.execute(
                    select(func.count())
                    .select_from(User)
                    .where(*audience_filter(audience, language))
                )
            ).scalar_one()

    async def create_broadcast(self, data: BroadcastInput, *, admin_id: int) -> Broadcast:
        text = data.text.strip()
        if not text or len(text) > 4000:
            raise ValidationError()
        if data.audience is BroadcastAudience.LANGUAGE and data.language not in ("uz", "ru", "en"):
            raise ValidationError()
        for button in data.buttons:
            if not button.get("text") or not button.get("url", "").startswith("https://"):
                raise ValidationError("broadcast_button")
        total = await self.audience_size(data.audience, data.language)
        async with self.uow() as uow:
            item = Broadcast(
                created_by=admin_id,
                text=text,
                buttons=data.buttons[:3],
                audience=data.audience,
                audience_language=data.language
                if data.audience is BroadcastAudience.LANGUAGE
                else None,
                status=BroadcastStatus.SCHEDULED,
                scheduled_at=self.clock(),
                total=total,
            )
            uow.session.add(item)
            await uow.flush()
            uow.audit.record(admin_id, "broadcast.create", "broadcast", item.id, {"total": total})
            await uow.commit()
        return item

    async def cancel_broadcast(self, broadcast_id: int, *, admin_id: int) -> Broadcast:
        async with self.uow() as uow:
            item = await uow.session.get(Broadcast, broadcast_id, with_for_update=True)
            if item is None:
                raise NotFoundError()
            if item.status in (BroadcastStatus.SCHEDULED, BroadcastStatus.RUNNING):
                item.status = BroadcastStatus.CANCELLED
                item.finished_at = self.clock()
                uow.audit.record(admin_id, "broadcast.cancel", "broadcast", item.id)
                await uow.commit()
        return item

    # ------------------------------------------------------------------ audit

    async def audit(self, *, page: int = 1, per_page: int = 50) -> Page[AuditLog]:
        async with self.uow() as uow:
            s = uow.session
            total = (await s.execute(select(func.count()).select_from(AuditLog))).scalar_one()
            items = (
                (
                    await s.execute(
                        select(AuditLog)
                        .order_by(AuditLog.id.desc())
                        .limit(per_page)
                        .offset((max(1, page) - 1) * per_page)
                    )
                )
                .scalars()
                .all()
            )
        return Page(list(items), total, page, per_page)


def audience_filter(audience: BroadcastAudience, language: str | None) -> list[Any]:
    """Who receives a broadcast: never banned users or users who blocked the bot."""
    base: list[Any] = [User.is_banned.is_(False), User.bot_blocked.is_(False)]
    buyers = select(Order.user_id).where(Order.status.in_(PAID))
    if audience is BroadcastAudience.LANGUAGE:
        base.append(User.language == language)
    elif audience is BroadcastAudience.BUYERS:
        base.append(User.id.in_(buyers))
    elif audience is BroadcastAudience.NON_BUYERS:
        base.append(User.id.not_in(buyers))
    return base
