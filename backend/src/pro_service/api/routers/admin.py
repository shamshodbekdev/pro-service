"""Admin API used by the admin Mini App (``/admin``).

Roles: ``support`` sees the dashboard, orders, users, tickets and reviews; ``admin``
also changes the catalog, orders, promo codes, banners, broadcasts and settings;
``super_admin`` manages admins and the audit log.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field

from pro_service.api.deps import (
    AdminDep,
    NotifierDep,
    ServicesDep,
    SuperAdminDep,
    SupportDep,
    rate_limit,
)
from pro_service.api.schemas import Model, PageOut, page_out
from pro_service.bitrefill.client import ProductInfo
from pro_service.core.exceptions import ForbiddenError, NotFoundError, ValidationError
from pro_service.db.models import (
    Banner,
    BitrefillPurchase,
    Broadcast,
    Order,
    PaymentCard,
    Product,
    PromoCode,
    Receipt,
    Review,
    User,
)
from pro_service.domain.enums import (
    AdminRole,
    BroadcastAudience,
    CardType,
    DeliveryType,
    MediaType,
    OrderStatus,
    PromoKind,
    ReviewStatus,
    TicketStatus,
)
from pro_service.services.admin import (
    AdminProduct,
    BannerInput,
    BroadcastInput,
    ProductChanges,
    PromoInput,
)
from pro_service.services.cards import CardInput
from pro_service.services.settings import RuntimeSettings

router = APIRouter(prefix="/v1/admin", tags=["admin"])

I18n = dict[str, str]


# --------------------------------------------------------------------------- schemas


class UserBrief(Model):
    id: int
    name: str
    username: str | None
    phone: str | None
    language: str
    is_banned: bool
    bot_blocked: bool
    points: int
    registered_at: datetime | None
    created_at: datetime


def user_brief(u: User) -> UserBrief:
    return UserBrief(
        id=u.id,
        name=u.display_name,
        username=u.username,
        phone=u.phone,
        language=u.language,
        is_banned=u.is_banned,
        bot_blocked=u.bot_blocked,
        points=u.points,
        registered_at=u.registered_at,
        created_at=u.created_at,
    )


class AdminOrderOut(Model):
    id: int
    public_id: str
    status: str
    user: UserBrief
    product_id: int
    product_name: I18n
    service: str
    price: int
    discount: int
    total: int
    payment_method: str | None
    auto_renew: bool
    is_renewal: bool
    admin_note: str | None
    created_at: datetime
    paid_at: datetime | None
    delivered_at: datetime | None
    cancelled_at: datetime | None
    refunded_at: datetime | None
    expires_at: datetime
    delivery_type: str
    attention_reason: str | None
    reject_reason: str | None
    reviewed_by: int | None
    reviewed_at: datetime | None
    card_last4: str | None


def admin_order(o: Order) -> AdminOrderOut:
    return AdminOrderOut(
        id=o.id,
        public_id=o.public_id,
        status=o.status.value,
        user=user_brief(o.user),
        product_id=o.product_id,
        product_name=o.product_name,
        service=o.product.service,
        price=o.price_tiyin,
        discount=o.discount_tiyin,
        total=o.total_tiyin,
        payment_method=o.payment_method.value if o.payment_method else None,
        auto_renew=o.auto_renew,
        is_renewal=o.renewal_of_id is not None,
        admin_note=o.admin_note,
        created_at=o.created_at,
        paid_at=o.paid_at,
        delivered_at=o.delivered_at,
        cancelled_at=o.cancelled_at,
        refunded_at=o.refunded_at,
        expires_at=o.expires_at,
        delivery_type=o.product.delivery_type.value,
        attention_reason=o.attention_reason,
        reject_reason=o.reject_reason,
        reviewed_by=o.reviewed_by,
        reviewed_at=o.reviewed_at,
        card_last4=str((o.card_snapshot or {}).get("number", ""))[-4:] or None,
    )


class ReceiptOut(Model):
    id: int
    order_id: int
    status: str
    kind: str
    file_name: str | None
    mime_type: str | None
    has_file: bool
    reviewed_by: int | None
    reviewed_at: datetime | None
    reject_reason: str | None
    created_at: datetime


def receipt_out(r: Receipt) -> ReceiptOut:
    return ReceiptOut(
        id=r.id,
        order_id=r.order_id,
        status=r.status.value,
        kind=r.kind,
        file_name=r.file_name,
        mime_type=r.mime_type,
        has_file=bool(r.file_path or r.file_id),
        reviewed_by=r.reviewed_by,
        reviewed_at=r.reviewed_at,
        reject_reason=r.reject_reason,
        created_at=r.created_at,
    )


class PaymentQueueItem(Model):
    receipt: ReceiptOut
    order: AdminOrderOut


class PurchaseOut(Model):
    status: str
    product_id: str
    package_id: str | None
    value: str | None
    invoice_id: str | None
    invoice_status: str | None
    attempts: int
    last_error: str | None
    created_at: datetime
    completed_at: datetime | None


def purchase_out(p: BitrefillPurchase) -> PurchaseOut:
    return PurchaseOut(
        status=p.status.value,
        product_id=p.product_id,
        package_id=p.package_id,
        value=p.value,
        invoice_id=p.invoice_id,
        invoice_status=p.invoice_status,
        attempts=p.attempts,
        last_error=p.last_error,
        created_at=p.created_at,
        completed_at=p.completed_at,
    )


class ReviewDecisionOut(Model):
    handled: bool
    reviewer_id: int | None
    reviewer_name: str | None
    order: AdminOrderOut


class RejectIn(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class RetryIn(BaseModel):
    force: bool = False


class CardAdminOut(Model):
    id: int
    masked: str
    last4: str
    holder_name: str
    card_type: str
    bank: str
    is_primary: bool
    is_active: bool
    last_used_at: datetime | None
    label: str = ""
    auto_enabled: bool = False


def card_admin(c: PaymentCard) -> CardAdminOut:
    return CardAdminOut(
        id=c.id,
        masked=c.masked,
        last4=c.number[-4:],
        holder_name=c.holder_name,
        card_type=c.card_type.value,
        bank=c.bank,
        is_primary=c.is_primary,
        is_active=c.is_active,
        last_used_at=c.last_used_at,
        label=c.label,
        auto_enabled=c.auto_enabled,
    )


class CardIn(BaseModel):
    number: str = Field(min_length=12, max_length=32)
    holder_name: str = Field(min_length=1, max_length=128)
    card_type: CardType = CardType.HUMO
    bank: str = Field(default="", max_length=64)
    is_primary: bool = False
    is_active: bool = True
    label: str = Field(default="", max_length=64)
    auto_enabled: bool = False


class CardNumberOut(Model):
    number: str


class BalanceOut(Model):
    amount: str
    currency: str
    low: bool


class BitrefillStatusOut(Model):
    source: str  # db | env | none
    masked: str | None
    updated_at: str | None
    updated_by: int | None
    balance: BalanceOut | None


class BitrefillKeyIn(BaseModel):
    key: str = Field(min_length=16, max_length=512)


class BitrefillTestOut(Model):
    ok: bool
    error: str | None
    balance: BalanceOut | None


class BitrefillPackageOut(Model):
    id: str
    value: str
    price: str | None


class BitrefillRangeOut(Model):
    min: str
    max: str
    step: str
    price_rate: str | None


class BitrefillProductOut(Model):
    id: str
    name: str
    country_code: str
    country_name: str
    currency: str
    image: str | None
    in_stock: bool
    packages: list[BitrefillPackageOut]
    range: BitrefillRangeOut | None


def bitrefill_product(p: ProductInfo) -> BitrefillProductOut:
    return BitrefillProductOut(
        id=p.id,
        name=p.name,
        country_code=p.country_code,
        country_name=p.country_name,
        currency=p.currency,
        image=p.image,
        in_stock=p.in_stock,
        packages=[
            BitrefillPackageOut(
                id=x.id, value=x.value, price=str(x.price) if x.price is not None else None
            )
            for x in p.packages
        ],
        range=BitrefillRangeOut(
            min=str(p.range.min),
            max=str(p.range.max),
            step=str(p.range.step),
            price_rate=str(p.range.price_rate) if p.range.price_rate is not None else None,
        )
        if p.range
        else None,
    )


class AdminPaymentOut(Model):
    id: int
    provider: str
    method: str
    status: str
    amount: int
    external_id: str
    created_at: datetime
    completed_at: datetime | None


class AdminOrderDetail(AdminOrderOut):
    payments: list[AdminPaymentOut]
    receipts: list[ReceiptOut]
    purchase: PurchaseOut | None


class DayOut(Model):
    day: str
    orders: int
    revenue: int


class TopProductOut(Model):
    product_id: int
    name: I18n
    service: str
    orders: int
    revenue: int


class LowStockOut(Model):
    product_id: int
    name: I18n
    service: str
    stock: int
    threshold: int


class DashboardOut(Model):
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
    days: list[DayOut]
    top_products: list[TopProductOut]
    low_stock: list[LowStockOut]
    bitrefill_balance: BalanceOut | None


class AdminProductOut(Model):
    id: int
    slug: str
    category_id: int
    service: str
    name: I18n
    short_description: I18n
    description: I18n
    emoji: str
    custom_emoji_id: str | None
    duration_days: int
    price: int
    old_price: int | None
    is_active: bool
    is_popular: bool
    auto_renew_available: bool
    position: int
    sold_count: int
    stock: int
    low_stock_threshold: int
    delivery_type: str
    bitrefill_product_id: str | None
    bitrefill_package_id: str | None
    bitrefill_value: str | None
    bitrefill_name: str | None
    bitrefill_cost: str | None
    bitrefill_currency: str | None


def admin_product(item: AdminProduct) -> AdminProductOut:
    p: Product = item.product
    return AdminProductOut(
        id=p.id,
        slug=p.slug,
        category_id=p.category_id,
        service=p.service,
        name=p.name,
        short_description=p.short_description or {},
        description=p.description or {},
        emoji=p.emoji,
        custom_emoji_id=p.custom_emoji_id,
        duration_days=p.duration_days,
        price=p.price_tiyin,
        old_price=p.old_price_tiyin,
        is_active=p.is_active,
        is_popular=p.is_popular,
        auto_renew_available=p.auto_renew_available,
        position=p.position,
        sold_count=p.sold_count,
        stock=item.stock,
        low_stock_threshold=p.low_stock_threshold,
        delivery_type=p.delivery_type.value,
        bitrefill_product_id=p.bitrefill_product_id,
        bitrefill_package_id=p.bitrefill_package_id,
        bitrefill_value=p.bitrefill_value,
        bitrefill_name=p.bitrefill_name,
        bitrefill_cost=p.bitrefill_cost,
        bitrefill_currency=p.bitrefill_currency,
    )


class ProductIn(BaseModel):
    category_id: int | None = None
    service: str | None = Field(default=None, max_length=48, pattern=r"^[a-z0-9_-]+$")
    name: I18n | None = None
    short_description: I18n | None = None
    description: I18n | None = None
    duration_days: int | None = Field(default=None, ge=1, le=3650)
    price: int | None = Field(default=None, ge=0)
    old_price: int | None = Field(default=None, ge=0)
    clear_old_price: bool = False
    is_active: bool | None = None
    is_popular: bool | None = None
    auto_renew_available: bool | None = None
    position: int | None = None
    low_stock_threshold: int | None = Field(default=None, ge=0, le=1000)
    custom_emoji_id: str | None = Field(default=None, max_length=32)
    emoji: str | None = Field(default=None, max_length=16)
    delivery_type: DeliveryType | None = None
    bitrefill_product_id: str | None = Field(default=None, max_length=128)
    bitrefill_package_id: str | None = Field(default=None, max_length=160)
    bitrefill_value: str | None = Field(default=None, max_length=32, pattern=r"^$|^\d+(\.\d+)?$")
    bitrefill_name: str | None = Field(default=None, max_length=160)
    bitrefill_cost: str | None = Field(default=None, max_length=32)
    bitrefill_currency: str | None = Field(default=None, max_length=8)

    def changes(self) -> ProductChanges:
        return ProductChanges(**self.model_dump())


class ProductCreateIn(ProductIn):
    slug: str = Field(min_length=2, max_length=96, pattern=r"^[a-z0-9-]+$")


class StockIn(BaseModel):
    lines: list[str] = Field(min_length=1, max_length=1000)


class StockOut(Model):
    added: int
    duplicates: int
    stock: int


class CategoryAdminOut(Model):
    id: int
    slug: str
    name: I18n
    emoji: str
    custom_emoji_id: str | None
    position: int
    is_active: bool
    product_count: int


class CategoryIn(BaseModel):
    name: I18n | None = None
    is_active: bool | None = None
    position: int | None = None
    custom_emoji_id: str | None = Field(default=None, max_length=32)


class UserDetailOut(UserBrief):
    full_name: str | None
    role: str | None
    orders: int
    spent: int
    active_subscriptions: int
    recent_orders: list[AdminOrderOut]


class BanIn(BaseModel):
    banned: bool


class PointsIn(BaseModel):
    delta: int = Field(ge=-1_000_000, le=1_000_000)
    note: str = Field(default="", max_length=255)


class AdminOut(Model):
    user_id: int
    role: str
    name: str | None
    username: str | None


class AdminIn(BaseModel):
    user_id: int
    role: Literal["admin", "support"] | None


class NoteIn(BaseModel):
    note: str = Field(max_length=2000)


class RefundIn(BaseModel):
    note: str | None = Field(default=None, max_length=2000)


class DeliverIn(BaseModel):
    credentials: str = Field(min_length=1, max_length=4000)


class PromoOut(Model):
    id: int
    code: str
    kind: str
    value: int
    max_uses: int | None
    per_user_limit: int
    used_count: int
    min_order: int
    expires_at: datetime | None
    is_active: bool
    product_ids: list[int]
    created_at: datetime


def promo_out(p: PromoCode) -> PromoOut:
    return PromoOut(
        id=p.id,
        code=p.code,
        kind=p.kind.value,
        value=p.value,
        max_uses=p.max_uses,
        per_user_limit=p.per_user_limit,
        used_count=p.used_count,
        min_order=p.min_order_tiyin,
        expires_at=p.expires_at,
        is_active=p.is_active,
        product_ids=[x.id for x in p.products],
        created_at=p.created_at,
    )


class PromoSaveIn(BaseModel):
    code: str = Field(min_length=2, max_length=32)
    kind: PromoKind
    value: int = Field(gt=0)
    max_uses: int | None = Field(default=None, ge=1)
    per_user_limit: int = Field(default=1, ge=1, le=100)
    min_order: int = Field(default=0, ge=0)
    expires_at: datetime | None = None
    is_active: bool = True
    product_ids: list[int] = Field(default_factory=list, max_length=200)


class BannerAdminOut(Model):
    id: int
    title: I18n
    subtitle: I18n
    gradient: str
    product_id: int | None
    link: str | None
    position: int
    is_active: bool


def banner_admin(b: Banner) -> BannerAdminOut:
    return BannerAdminOut(
        id=b.id,
        title=b.title,
        subtitle=b.subtitle or {},
        gradient=b.gradient,
        product_id=b.product_id,
        link=b.link,
        position=b.position,
        is_active=b.is_active,
    )


class BannerIn(BaseModel):
    title: I18n
    subtitle: I18n = Field(default_factory=dict)
    gradient: str = Field(default="from-violet-600 to-indigo-600", max_length=64)
    product_id: int | None = None
    link: str | None = Field(default=None, max_length=255, pattern=r"^https://")
    position: int = 0
    is_active: bool = True


class AdminReviewOut(Model):
    id: int
    order_id: int
    rating: int
    text: str | None
    status: str
    user: UserBrief
    product_name: I18n
    service: str
    created_at: datetime


def admin_review(r: Review) -> AdminReviewOut:
    return AdminReviewOut(
        id=r.id,
        order_id=r.order_id,
        rating=r.rating,
        text=r.text,
        status=r.status.value,
        user=user_brief(r.user),
        product_name=r.product.name,
        service=r.product.service,
        created_at=r.created_at,
    )


class ModerateIn(BaseModel):
    approve: bool


class AdminTicketOut(Model):
    id: int
    status: str
    subject: str
    user: UserBrief
    last_message_at: datetime
    created_at: datetime


class AdminTicketMessageOut(Model):
    id: int
    sender: str
    text: str | None
    has_media: bool
    created_at: datetime


class ReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class ReplyOut(Model):
    delivered: bool
    messages: list[AdminTicketMessageOut]


class ButtonIn(BaseModel):
    text: str = Field(min_length=1, max_length=64)
    url: str = Field(max_length=255, pattern=r"^https://")


class BroadcastIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    audience: BroadcastAudience = BroadcastAudience.ALL
    language: Literal["uz", "ru", "en"] | None = None
    buttons: list[ButtonIn] = Field(default_factory=list, max_length=3)


class BroadcastOut(Model):
    id: int
    text: str
    audience: str
    language: str | None
    status: str
    total: int
    sent: int
    blocked: int
    failed: int
    buttons: list[dict[str, str]]
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


def broadcast_out(b: Broadcast) -> BroadcastOut:
    return BroadcastOut(
        id=b.id,
        text=b.text,
        audience=b.audience.value,
        language=b.audience_language,
        status=b.status.value,
        total=b.total,
        sent=b.sent,
        blocked=b.blocked,
        failed=b.failed,
        buttons=list(b.buttons or []),
        created_at=b.created_at,
        started_at=b.started_at,
        finished_at=b.finished_at,
    )


class AudienceOut(Model):
    total: int


class EmojiOut(Model):
    key: str
    fallback: str
    custom_emoji_id: str | None
    description: str


class EmojiIn(BaseModel):
    custom_emoji_id: str | None = Field(default=None, max_length=32)
    fallback: str | None = Field(default=None, max_length=16)


class AuditOut(Model):
    id: int
    admin_id: int
    action: str
    entity: str
    entity_id: str | None
    data: dict[str, Any]
    created_at: datetime


# Payment settings only super admins may change (ADR-0015).
SUPER_ADMIN_SETTINGS = {
    # payments (ADR-0015, ADR-0018)
    "payment_mode",
    "listener_down_fallback",
    "amount_offset_min",
    "amount_offset_max",
    "humo_bot_username",
    "order_expiry_minutes",
    "receipt_reminder_minutes",
    "card_strategy",
    "payment_instructions",
    # Bitrefill (ADR-0016)
    "bitrefill_low_balance",
    "bitrefill_sync_minutes",
    "cost_tolerance_percent",
    "unavailable_hidden",
    # pricing rules (ADR-0017)
    "fx_mode",
    "fx_manual_rates",
    "fx_buffer_percent",
    "fx_refresh_hours",
    "default_markup_percent",
    "price_rounding",
    "price_ending",
    "min_profit_uzs",
    "min_profit_percent",
}
# Changing these recalculates markup prices at once.
PRICING_SETTINGS = {
    "fx_mode",
    "fx_manual_rates",
    "fx_buffer_percent",
    "default_markup_percent",
    "price_rounding",
    "price_ending",
    "min_profit_uzs",
    "min_profit_percent",
}

# Settings the panel may change. Only infrastructure (database, Redis, bot token,
# encryption key) stays in .env; every business setting lives here.
EDITABLE_SETTINGS = SUPER_ADMIN_SETTINGS | {
    "brand_name",
    "welcome_text",
    "support_text",
    "support_username",
    "reviews_channel_url",
    "post_reviews_to_channel",
    "referral_points_registration",
    "referral_points_purchase",
    "custom_emoji_enabled",
    "low_stock_alerts",
    "maintenance_mode",
    "channel_check_enabled",
}


# --------------------------------------------------------------------------- dashboard


@router.get("/dashboard", response_model=DashboardOut)
async def dashboard(principal: SupportDep, services: ServicesDep) -> DashboardOut:
    d = asdict(await services.admin.dashboard())
    return DashboardOut.model_validate({**d, "bitrefill_balance": await _balance(services)})


async def _balance(services: Any, *, fresh: bool = False) -> BalanceOut | None:
    balance = await services.bitrefill.balance(fresh=fresh)
    if balance is None:
        return None
    runtime = await services.container.runtime.get()
    threshold = runtime.bitrefill_low_balance
    return BalanceOut(
        amount=str(balance.amount),
        currency=balance.currency,
        low=threshold > 0 and float(balance.amount) < threshold,
    )


@router.get("/counters", response_model=dict[str, int])
async def counters(principal: SupportDep, services: ServicesDep) -> dict[str, int]:
    """Badge numbers for the menu (polled by the panel)."""
    return await services.admin.counters()


# --------------------------------------------------------------------------- orders


@router.get("/orders", response_model=PageOut[AdminOrderOut])
async def orders(
    principal: SupportDep,
    services: ServicesDep,
    status: OrderStatus | None = None,
    q: str | None = None,
    user_id: int | None = None,
    page: int = 1,
) -> PageOut[AdminOrderOut]:
    result = await services.admin.orders(status=status, query=q, user_id=user_id, page=page)
    return page_out(result, [admin_order(o) for o in result.items])


@router.get("/orders/{order_id}", response_model=AdminOrderDetail)
async def order(order_id: int, principal: SupportDep, services: ServicesDep) -> AdminOrderDetail:
    o, payments = await services.admin.order(order_id)
    receipts, purchase = await services.admin.order_extras(order_id)
    return AdminOrderDetail(
        **admin_order(o).model_dump(),
        receipts=[receipt_out(r) for r in receipts],
        purchase=purchase_out(purchase) if purchase else None,
        payments=[
            AdminPaymentOut(
                id=p.id,
                provider=p.provider,
                method=p.method.value,
                status=p.status.value,
                amount=p.amount_tiyin,
                external_id=p.external_id,
                created_at=p.created_at,
                completed_at=p.completed_at,
            )
            for p in payments
        ],
    )


@router.post("/orders/{order_id}/cancel", response_model=AdminOrderOut)
async def cancel_order(order_id: int, principal: AdminDep, services: ServicesDep) -> AdminOrderOut:
    await services.admin.cancel_order(order_id, admin_id=principal.id)
    return admin_order((await services.admin.order(order_id))[0])


@router.post("/orders/{order_id}/refund", response_model=AdminOrderOut)
async def refund_order(
    order_id: int, body: RefundIn, principal: AdminDep, services: ServicesDep
) -> AdminOrderOut:
    await services.fulfillment.refund(order_id, admin_id=principal.id, note=body.note)
    return admin_order((await services.admin.order(order_id))[0])


@router.post("/orders/{order_id}/deliver", response_model=AdminOrderOut)
async def deliver_order(
    order_id: int,
    body: DeliverIn,
    principal: AdminDep,
    services: ServicesDep,
    notifier: NotifierDep,
) -> AdminOrderOut:
    await services.fulfillment.deliver_manually(order_id, body.credentials, admin_id=principal.id)
    return admin_order((await services.admin.order(order_id))[0])


@router.post("/orders/{order_id}/retry", response_model=AdminOrderOut)
async def retry_delivery(
    order_id: int, body: RetryIn, principal: AdminDep, services: ServicesDep
) -> AdminOrderOut:
    """Automatic delivery again (Bitrefill/stock). Never buys twice: checks first."""
    await services.fulfillment.retry(order_id, admin_id=principal.id, force=body.force)
    return admin_order((await services.admin.order(order_id))[0])


# --------------------------------------------------------------------------- payments


@router.get("/payments", response_model=PageOut[PaymentQueueItem])
async def payments(
    principal: AdminDep,
    services: ServicesDep,
    status: Literal["pending", "approved", "rejected", "history"] = "pending",
    q: str | None = None,
    page: int = 1,
) -> PageOut[PaymentQueueItem]:
    result = await services.admin.payments(status=status, query=q, page=page)
    return page_out(
        result,
        [
            PaymentQueueItem(receipt=receipt_out(r), order=admin_order(r.order))
            for r in result.items
        ],
    )


@router.get("/receipts/{receipt_id}/file")
async def receipt_file(
    receipt_id: int, principal: AdminDep, services: ServicesDep, notifier: NotifierDep
) -> Response:
    receipt = await services.checkout.receipt(receipt_id)
    if receipt.file_path:
        data, mime = await services.receipts.read(receipt.file_path)
    elif receipt.file_id:
        import io

        buffer = io.BytesIO()
        await notifier.bot.download(receipt.file_id, destination=buffer)
        data = buffer.getvalue()
        from pro_service.services.receipt_files import sniff

        mime = sniff(data) or "application/octet-stream"
    else:
        raise NotFoundError()
    return Response(
        data,
        media_type=mime,
        headers={"Cache-Control": "private, no-store", "Content-Disposition": "inline"},
    )


async def _decision(services: Any, notifier: Any, result: Any) -> ReviewDecisionOut:
    await notifier.on_receipt_reviewed(result)
    name = await notifier.admin_name(result.reviewer_id) if result.reviewer_id else None
    order = (await services.admin.order(result.order.id))[0]
    return ReviewDecisionOut(
        handled=result.handled,
        reviewer_id=result.reviewer_id,
        reviewer_name=name,
        order=admin_order(order),
    )


@router.post("/orders/{order_id}/approve", response_model=ReviewDecisionOut)
async def approve_payment(
    order_id: int, principal: AdminDep, services: ServicesDep, notifier: NotifierDep
) -> ReviewDecisionOut:
    result = await services.checkout.approve(order_id, admin_id=principal.id)
    return await _decision(services, notifier, result)


@router.post("/orders/{order_id}/reject", response_model=ReviewDecisionOut)
async def reject_payment(
    order_id: int,
    body: RejectIn,
    principal: AdminDep,
    services: ServicesDep,
    notifier: NotifierDep,
) -> ReviewDecisionOut:
    result = await services.checkout.reject(order_id, body.reason, admin_id=principal.id)
    return await _decision(services, notifier, result)


# --------------------------------------------------------------------------- cards


@router.get("/cards", response_model=list[CardAdminOut])
async def cards(principal: SuperAdminDep, services: ServicesDep) -> list[CardAdminOut]:
    return [card_admin(c) for c in await services.cards.list()]


@router.get("/cards/{card_id}/number", response_model=CardNumberOut)
async def card_number(
    card_id: int, principal: SuperAdminDep, services: ServicesDep
) -> CardNumberOut:
    """The full number, only for the edit form."""
    for card in await services.cards.list():
        if card.id == card_id:
            return CardNumberOut(number=card.number)
    raise NotFoundError()


def _card_input(body: CardIn) -> CardInput:
    return CardInput(
        number=body.number,
        holder_name=body.holder_name,
        card_type=body.card_type,
        bank=body.bank,
        is_primary=body.is_primary,
        is_active=body.is_active,
        label=body.label,
        auto_enabled=body.auto_enabled,
    )


@router.post("/cards", response_model=CardAdminOut, status_code=201)
async def create_card(
    body: CardIn, principal: SuperAdminDep, services: ServicesDep
) -> CardAdminOut:
    return card_admin(await services.cards.save(_card_input(body), admin_id=principal.id))


@router.put("/cards/{card_id}", response_model=CardAdminOut)
async def update_card(
    card_id: int, body: CardIn, principal: SuperAdminDep, services: ServicesDep
) -> CardAdminOut:
    card = await services.cards.save(_card_input(body), admin_id=principal.id, card_id=card_id)
    return card_admin(card)


@router.delete("/cards/{card_id}", status_code=204)
async def delete_card(card_id: int, principal: SuperAdminDep, services: ServicesDep) -> None:
    await services.cards.delete(card_id, admin_id=principal.id)


# --------------------------------------------------------------------------- bitrefill


async def _bitrefill_status(services: Any) -> BitrefillStatusOut:
    info = await services.bitrefill.info()
    return BitrefillStatusOut(
        source=info.source,
        masked=info.masked,
        updated_at=info.updated_at,
        updated_by=info.updated_by,
        balance=await _balance(services) if info.configured else None,
    )


@router.get("/bitrefill", response_model=BitrefillStatusOut)
async def bitrefill_status(principal: AdminDep, services: ServicesDep) -> BitrefillStatusOut:
    return await _bitrefill_status(services)


@router.put("/bitrefill/key", response_model=BitrefillStatusOut)
async def set_bitrefill_key(
    body: BitrefillKeyIn, principal: SuperAdminDep, services: ServicesDep
) -> BitrefillStatusOut:
    await services.bitrefill.keys.save(body.key, admin_id=principal.id)
    await services.bitrefill.forget_balance()
    return await _bitrefill_status(services)


@router.delete("/bitrefill/key", response_model=BitrefillStatusOut)
async def remove_bitrefill_key(
    principal: SuperAdminDep, services: ServicesDep
) -> BitrefillStatusOut:
    await services.bitrefill.keys.remove(admin_id=principal.id)
    await services.bitrefill.forget_balance()
    return await _bitrefill_status(services)


@router.post("/bitrefill/test", response_model=BitrefillTestOut)
async def test_bitrefill(principal: SuperAdminDep, services: ServicesDep) -> BitrefillTestOut:
    """Ping and balance with the current key (read-only calls)."""
    await rate_limit(services, f"bitrefill-test:{principal.id}", limit=5, window=60)
    result = await services.bitrefill.test()
    balance = None
    if result.balance is not None:
        runtime = await services.container.runtime.get()
        threshold = runtime.bitrefill_low_balance
        balance = BalanceOut(
            amount=str(result.balance.amount),
            currency=result.balance.currency,
            low=threshold > 0 and float(result.balance.amount) < threshold,
        )
    return BitrefillTestOut(ok=result.ok, error=result.error, balance=balance)


@router.get("/bitrefill/products", response_model=list[BitrefillProductOut])
async def bitrefill_search(
    principal: AdminDep, services: ServicesDep, q: str, country: str | None = None
) -> list[BitrefillProductOut]:
    query = q.strip()
    if not 1 <= len(query) <= 100:
        raise ValidationError()
    await rate_limit(services, f"bitrefill-search:{principal.id}", limit=20, window=60)
    return [bitrefill_product(p) for p in await services.bitrefill.search(query, country=country)]


@router.get("/bitrefill/products/{product_id}", response_model=BitrefillProductOut)
async def bitrefill_product_detail(
    product_id: str, principal: AdminDep, services: ServicesDep
) -> BitrefillProductOut:
    await rate_limit(services, f"bitrefill-search:{principal.id}", limit=20, window=60)
    return bitrefill_product(await services.bitrefill.product(product_id))


@router.put("/orders/{order_id}/note", response_model=AdminOrderOut)
async def order_note(
    order_id: int, body: NoteIn, principal: SupportDep, services: ServicesDep
) -> AdminOrderOut:
    await services.admin.set_note(order_id, body.note, admin_id=principal.id)
    return admin_order((await services.admin.order(order_id))[0])


# --------------------------------------------------------------------------- catalog


@router.get("/products", response_model=list[AdminProductOut])
async def products(principal: SupportDep, services: ServicesDep) -> list[AdminProductOut]:
    return [admin_product(p) for p in await services.admin.products()]


@router.get("/products/{product_id}", response_model=AdminProductOut)
async def product(product_id: int, principal: SupportDep, services: ServicesDep) -> AdminProductOut:
    return admin_product(await services.admin.product(product_id))


@router.patch("/products/{product_id}", response_model=AdminProductOut)
async def update_product(
    product_id: int,
    body: ProductIn,
    principal: AdminDep,
    services: ServicesDep,
    notifier: NotifierDep,
) -> AdminProductOut:
    item = await services.admin.update_product(product_id, body.changes(), admin_id=principal.id)
    if body.bitrefill_product_id:
        # Read the real cost and availability of the new link right away.
        from pro_service.api.routers.admin_pricing import start_product_sync

        await start_product_sync(services, notifier, product_id)
    return admin_product(item)


@router.post("/products", response_model=AdminProductOut, status_code=201)
async def create_product(
    body: ProductCreateIn, principal: AdminDep, services: ServicesDep
) -> AdminProductOut:
    data = body.model_dump()
    slug = data.pop("slug")
    item = await services.admin.create_product(slug, ProductChanges(**data), admin_id=principal.id)
    return admin_product(item)


@router.post("/products/{product_id}/stock", response_model=StockOut)
async def add_stock(
    product_id: int, body: StockIn, principal: AdminDep, services: ServicesDep
) -> StockOut:
    added, dupes = await services.admin.add_stock(product_id, body.lines, admin_id=principal.id)
    item = await services.admin.product(product_id)
    return StockOut(added=added, duplicates=dupes, stock=item.stock)


@router.get("/categories", response_model=list[CategoryAdminOut])
async def categories(principal: SupportDep, services: ServicesDep) -> list[CategoryAdminOut]:
    return [
        CategoryAdminOut(
            id=c.id,
            slug=c.slug,
            name=c.name,
            emoji=c.emoji,
            custom_emoji_id=c.custom_emoji_id,
            position=c.position,
            is_active=c.is_active,
            product_count=n,
        )
        for c, n in await services.admin.categories()
    ]


@router.patch("/categories/{category_id}", response_model=CategoryAdminOut)
async def update_category(
    category_id: int, body: CategoryIn, principal: AdminDep, services: ServicesDep
) -> CategoryAdminOut:
    await services.admin.update_category(
        category_id, admin_id=principal.id, **body.model_dump(exclude_unset=True)
    )
    for c, n in await services.admin.categories():
        if c.id == category_id:
            return CategoryAdminOut(
                id=c.id,
                slug=c.slug,
                name=c.name,
                emoji=c.emoji,
                custom_emoji_id=c.custom_emoji_id,
                position=c.position,
                is_active=c.is_active,
                product_count=n,
            )
    raise ValidationError()  # pragma: no cover


# --------------------------------------------------------------------------- users


@router.get("/users", response_model=PageOut[UserBrief])
async def users(
    principal: SupportDep,
    services: ServicesDep,
    q: str | None = None,
    banned: bool | None = None,
    page: int = 1,
) -> PageOut[UserBrief]:
    result = await services.admin.users(q, page=page, banned=banned)
    return page_out(result, [user_brief(u) for u in result.items])


async def _user_detail(services: Any, user_id: int) -> UserDetailOut:
    d = await services.admin.user(user_id)
    return UserDetailOut(
        **user_brief(d.user).model_dump(),
        full_name=d.user.full_name,
        role=d.role.value if d.role else None,
        orders=d.orders,
        spent=d.spent,
        active_subscriptions=d.active_subscriptions,
        recent_orders=[admin_order(o) for o in d.recent_orders],
    )


@router.get("/users/{user_id}", response_model=UserDetailOut)
async def user(user_id: int, principal: SupportDep, services: ServicesDep) -> UserDetailOut:
    return await _user_detail(services, user_id)


@router.post("/users/{user_id}/ban", response_model=UserDetailOut)
async def ban_user(
    user_id: int, body: BanIn, principal: AdminDep, services: ServicesDep
) -> UserDetailOut:
    await services.admin.set_banned(user_id, body.banned, admin_id=principal.id)
    return await _user_detail(services, user_id)


@router.post("/users/{user_id}/points", response_model=UserDetailOut)
async def adjust_points(
    user_id: int, body: PointsIn, principal: AdminDep, services: ServicesDep
) -> UserDetailOut:
    await services.admin.adjust_points(user_id, body.delta, body.note, admin_id=principal.id)
    return await _user_detail(services, user_id)


@router.get("/admins", response_model=list[AdminOut])
async def admins(principal: SuperAdminDep, services: ServicesDep) -> list[AdminOut]:
    return [
        AdminOut(
            user_id=uid,
            role=role.value,
            name=u.display_name if u else None,
            username=u.username if u else None,
        )
        for uid, role, u in await services.admin.admins()
    ]


@router.put("/admins", response_model=list[AdminOut])
async def set_admin(
    body: AdminIn, principal: SuperAdminDep, services: ServicesDep
) -> list[AdminOut]:
    role = AdminRole(body.role) if body.role else None
    await services.admin.set_admin(body.user_id, role, admin_id=principal.id)
    return await admins(principal, services)


# --------------------------------------------------------------------------- marketing


@router.get("/promos", response_model=list[PromoOut])
async def promos(principal: AdminDep, services: ServicesDep) -> list[PromoOut]:
    return [promo_out(p) for p in await services.admin.promos()]


@router.post("/promos", response_model=PromoOut, status_code=201)
async def create_promo(body: PromoSaveIn, principal: AdminDep, services: ServicesDep) -> PromoOut:
    return promo_out(
        await services.admin.save_promo(PromoInput(**body.model_dump()), admin_id=principal.id)
    )


@router.put("/promos/{promo_id}", response_model=PromoOut)
async def update_promo(
    promo_id: int, body: PromoSaveIn, principal: AdminDep, services: ServicesDep
) -> PromoOut:
    return promo_out(
        await services.admin.save_promo(
            PromoInput(**body.model_dump()), admin_id=principal.id, promo_id=promo_id
        )
    )


@router.get("/banners", response_model=list[BannerAdminOut])
async def banners(principal: AdminDep, services: ServicesDep) -> list[BannerAdminOut]:
    return [banner_admin(b) for b in await services.admin.banners()]


@router.post("/banners", response_model=BannerAdminOut, status_code=201)
async def create_banner(
    body: BannerIn, principal: AdminDep, services: ServicesDep
) -> BannerAdminOut:
    banner = await services.admin.save_banner(
        BannerInput(**body.model_dump()), admin_id=principal.id
    )
    return banner_admin(banner)


@router.put("/banners/{banner_id}", response_model=BannerAdminOut)
async def update_banner(
    banner_id: int, body: BannerIn, principal: AdminDep, services: ServicesDep
) -> BannerAdminOut:
    banner = await services.admin.save_banner(
        BannerInput(**body.model_dump()), admin_id=principal.id, banner_id=banner_id
    )
    return banner_admin(banner)


@router.delete("/banners/{banner_id}", status_code=204)
async def delete_banner(banner_id: int, principal: AdminDep, services: ServicesDep) -> None:
    await services.admin.delete_banner(banner_id, admin_id=principal.id)


@router.get("/broadcasts", response_model=list[BroadcastOut])
async def broadcasts(principal: AdminDep, services: ServicesDep) -> list[BroadcastOut]:
    return [broadcast_out(b) for b in await services.admin.broadcasts()]


@router.get("/broadcasts/audience", response_model=AudienceOut)
async def audience(
    principal: AdminDep,
    services: ServicesDep,
    audience: BroadcastAudience = BroadcastAudience.ALL,
    language: str | None = None,
) -> AudienceOut:
    return AudienceOut(total=await services.admin.audience_size(audience, language))


@router.post("/broadcasts", response_model=BroadcastOut, status_code=201)
async def create_broadcast(
    body: BroadcastIn, principal: AdminDep, services: ServicesDep
) -> BroadcastOut:
    item = await services.admin.create_broadcast(
        BroadcastInput(
            text=body.text,
            audience=body.audience,
            language=body.language,
            buttons=[b.model_dump() for b in body.buttons],
        ),
        admin_id=principal.id,
    )
    return broadcast_out(item)


@router.post("/broadcasts/{broadcast_id}/cancel", response_model=BroadcastOut)
async def cancel_broadcast(
    broadcast_id: int, principal: AdminDep, services: ServicesDep
) -> BroadcastOut:
    return broadcast_out(await services.admin.cancel_broadcast(broadcast_id, admin_id=principal.id))


# --------------------------------------------------------------------------- moderation


@router.get("/reviews", response_model=PageOut[AdminReviewOut])
async def reviews(
    principal: SupportDep,
    services: ServicesDep,
    status: ReviewStatus | None = None,
    page: int = 1,
) -> PageOut[AdminReviewOut]:
    result = await services.admin.reviews(status, page=page)
    return page_out(result, [admin_review(r) for r in result.items])


@router.post("/reviews/{review_id}/moderate", response_model=AdminReviewOut)
async def moderate_review(
    review_id: int, body: ModerateIn, principal: AdminDep, services: ServicesDep
) -> AdminReviewOut:
    await services.reviews.moderate(review_id, approve=body.approve, admin_id=principal.id)
    return admin_review(await services.admin.review(review_id))


@router.get("/tickets", response_model=PageOut[AdminTicketOut])
async def tickets(
    principal: SupportDep,
    services: ServicesDep,
    status: TicketStatus | None = None,
    page: int = 1,
) -> PageOut[AdminTicketOut]:
    result = await services.admin.tickets(status, page=page)
    return page_out(
        result,
        [
            AdminTicketOut(
                id=t.id,
                status=t.status.value,
                subject=t.subject,
                user=user_brief(t.user),
                last_message_at=t.last_message_at,
                created_at=t.created_at,
            )
            for t in result.items
        ],
    )


async def _ticket_messages(services: Any, ticket_id: int) -> list[AdminTicketMessageOut]:
    return [
        AdminTicketMessageOut(
            id=m.id,
            sender=m.sender.value,
            text=m.text,
            has_media=m.media_type is not MediaType.NONE,
            created_at=m.created_at,
        )
        for m in await services.support.messages(ticket_id)
    ]


@router.get("/tickets/{ticket_id}/messages", response_model=list[AdminTicketMessageOut])
async def ticket_messages(
    ticket_id: int, principal: SupportDep, services: ServicesDep
) -> list[AdminTicketMessageOut]:
    await services.support.get(ticket_id)
    return await _ticket_messages(services, ticket_id)


@router.post("/tickets/{ticket_id}/reply", response_model=ReplyOut)
async def reply_ticket(
    ticket_id: int,
    body: ReplyIn,
    principal: SupportDep,
    services: ServicesDep,
    notifier: NotifierDep,
) -> ReplyOut:
    post = await services.support.admin_reply(ticket_id, principal.id, body.text)
    delivered = await notifier.on_ticket_reply(post)
    return ReplyOut(delivered=delivered, messages=await _ticket_messages(services, ticket_id))


@router.post("/tickets/{ticket_id}/close", response_model=AdminTicketOut)
async def close_ticket(
    ticket_id: int, principal: SupportDep, services: ServicesDep, notifier: NotifierDep
) -> AdminTicketOut:
    t = await services.support.close(ticket_id, by_admin=principal.id)
    await notifier.on_ticket_closed(t.id, t.user_id)
    t = await services.support.get(ticket_id)
    return AdminTicketOut(
        id=t.id,
        status=t.status.value,
        subject=t.subject,
        user=user_brief(t.user),
        last_message_at=t.last_message_at,
        created_at=t.created_at,
    )


# --------------------------------------------------------------------------- settings


@router.get("/settings", response_model=dict[str, Any])
async def get_settings(principal: AdminDep, services: ServicesDep) -> dict[str, Any]:
    runtime = await services.container.runtime.get(fresh=True)
    return runtime.model_dump(mode="json", include=EDITABLE_SETTINGS)


@router.patch("/settings", response_model=dict[str, Any])
async def update_settings(
    body: dict[str, Any], principal: AdminDep, services: ServicesDep, notifier: NotifierDep
) -> dict[str, Any]:
    unknown = set(body) - EDITABLE_SETTINGS
    if unknown or not body:
        raise ValidationError()
    if set(body) & SUPER_ADMIN_SETTINGS and principal.role is not AdminRole.SUPER_ADMIN:
        raise ForbiddenError()
    try:
        RuntimeSettings.model_validate(
            {**(await services.container.runtime.get(fresh=True)).model_dump(), **body}
        )
    except Exception as exc:
        raise ValidationError() from exc
    runtime = await services.container.runtime.update(body, admin_id=principal.id)
    if "custom_emoji_enabled" in body:
        services.emoji.invalidate()
    if "humo_bot_username" in body:
        await services.humo_board.bump_config()  # the listener reconnects to the new bot
    if set(body) & PRICING_SETTINGS:
        from pro_service.jobs import automation

        await automation.notify_pricing(notifier, await services.pricing.reprice_all("rules"))
    return runtime.model_dump(mode="json", include=EDITABLE_SETTINGS)


@router.get("/emoji", response_model=list[EmojiOut])
async def emoji(principal: AdminDep, services: ServicesDep) -> list[EmojiOut]:
    return [
        EmojiOut(
            key=e.key,
            fallback=e.fallback,
            custom_emoji_id=e.custom_emoji_id,
            description=e.description,
        )
        for e in await services.admin.emoji_entries()
    ]


@router.patch("/emoji/{key}", response_model=EmojiOut)
async def update_emoji(
    key: str, body: EmojiIn, principal: AdminDep, services: ServicesDep
) -> EmojiOut:
    e = await services.admin.update_emoji(
        key, custom_emoji_id=body.custom_emoji_id, fallback=body.fallback, admin_id=principal.id
    )
    services.emoji.invalidate()
    return EmojiOut(
        key=e.key, fallback=e.fallback, custom_emoji_id=e.custom_emoji_id, description=e.description
    )


@router.get("/audit", response_model=PageOut[AuditOut])
async def audit(
    principal: SuperAdminDep, services: ServicesDep, page: int = 1
) -> PageOut[AuditOut]:
    result = await services.admin.audit(page=page)
    return page_out(
        result,
        [
            AuditOut(
                id=a.id,
                admin_id=a.admin_id,
                action=a.action,
                entity=a.entity,
                entity_id=a.entity_id,
                data=a.data or {},
                created_at=a.created_at,
            )
            for a in result.items
        ],
    )
