"""API response/request models and presenters (ORM → localized DTO).

Money is always integer **tiyin**. Admin-entered multilingual content is resolved to the
caller's language on the server, so the Mini App never deals with fallbacks.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from pro_service.core.brands import service_name
from pro_service.core.i18n import pick
from pro_service.db.models import Banner, Order, Payment, Receipt, Review, Subscription
from pro_service.domain.enums import (
    OrderStatus,
    PaymentMethod,
    PaymentStatus,
)
from pro_service.services.catalog import CategoryView, Page, ProductView
from pro_service.services.referral import ContestView
from pro_service.services.subscriptions import SubscriptionView


class Model(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class PageOut[T](Model):
    items: list[T]
    total: int
    page: int
    per_page: int
    pages: int


def page_out[S, T](page: Page[S], items: list[T]) -> PageOut[T]:
    return PageOut[T](
        items=items, total=page.total, page=page.page, per_page=page.per_page, pages=page.pages
    )


# --------------------------------------------------------------------------- catalog


class CategoryOut(Model):
    id: int
    slug: str
    name: str
    emoji: str
    product_count: int


class ProductBrief(Model):
    id: int
    slug: str
    service: str
    service_name: str
    name: str
    emoji: str
    duration_days: int
    image_url: str | None


class ProductOut(ProductBrief):
    category_id: int
    short_description: str
    description: str
    price: int
    old_price: int | None
    discount_percent: int
    stock: int
    in_stock: bool
    on_demand: bool
    sold_count: int
    rating: float | None
    reviews_count: int
    tags: list[str]
    is_popular: bool
    auto_renew_available: bool


class BannerOut(Model):
    id: int
    title: str
    subtitle: str
    gradient: str
    image_url: str | None
    product_id: int | None
    link: str | None


def media_url(path: str | None) -> str | None:
    return f"/api/media/{path}" if path else None


def category_out(view: CategoryView, lang: str) -> CategoryOut:
    c = view.category
    return CategoryOut(
        id=c.id,
        slug=c.slug,
        name=pick(c.name, lang),
        emoji=c.emoji,
        product_count=view.product_count,
    )


def product_brief(p: Any, lang: str) -> ProductBrief:
    return ProductBrief(
        id=p.id,
        slug=p.slug,
        service=p.service,
        service_name=service_name(p.service),
        name=pick(p.name, lang),
        emoji=p.emoji,
        duration_days=p.duration_days,
        image_url=media_url(p.image_path),
    )


def product_out(view: ProductView, lang: str) -> ProductOut:
    p = view.product
    brief = product_brief(p, lang)
    return ProductOut(
        **brief.model_dump(),
        category_id=p.category_id,
        short_description=pick(p.short_description, lang),
        description=pick(p.description, lang),
        price=p.price_tiyin,
        old_price=p.old_price_tiyin,
        discount_percent=p.discount_percent,
        stock=view.stock,
        in_stock=view.in_stock,
        on_demand=view.on_demand,
        sold_count=p.sold_count,
        rating=view.rating,
        reviews_count=view.reviews,
        tags=list(p.tags or []),
        is_popular=p.is_popular,
        auto_renew_available=p.auto_renew_available,
    )


def banner_out(b: Banner, lang: str) -> BannerOut:
    return BannerOut(
        id=b.id,
        title=pick(b.title, lang),
        subtitle=pick(b.subtitle, lang),
        gradient=b.gradient,
        image_url=media_url(b.image_path),
        product_id=b.product_id,
        link=b.link,
    )


# --------------------------------------------------------------------------- orders


class PaymentOut(Model):
    id: int
    external_id: str
    method: PaymentMethod
    provider: str
    status: PaymentStatus
    amount: int


class CardOut(Model):
    """The card the customer pays to (frozen on the order)."""

    number: str  # digits only; the client formats it
    holder_name: str
    card_type: str
    bank: str


class ReceiptBrief(Model):
    id: int
    status: str
    kind: str
    created_at: datetime
    reject_reason: str | None


class OrderOut(Model):
    id: int
    public_id: str
    status: OrderStatus
    product: ProductBrief
    product_name: str
    price: int
    discount: int
    total: int
    promo_code: str | None
    payment_method: PaymentMethod | None
    auto_renew: bool
    is_renewal: bool
    expires_at: datetime
    created_at: datetime
    paid_at: datetime | None
    delivered_at: datetime | None
    can_review: bool = False
    payment: PaymentOut | None = None
    card: CardOut | None = None
    reject_reason: str | None = None
    receipt: ReceiptBrief | None = None
    # ADR-0018: exact amount to transfer; "auto" orders are confirmed by the HUMO listener.
    amount_due: int = 0
    pay_flow: str = "receipt"
    receipts_allowed: bool = True


def payment_out(p: Payment) -> PaymentOut:
    return PaymentOut(
        id=p.id,
        external_id=p.external_id,
        method=p.method,
        provider=p.provider,
        status=p.status,
        amount=p.amount_tiyin,
    )


def card_out(snapshot: dict[str, Any] | None) -> CardOut | None:
    if not snapshot:
        return None
    return CardOut(
        number=str(snapshot.get("number", "")),
        holder_name=str(snapshot.get("holder_name", "")),
        card_type=str(snapshot.get("card_type", "")),
        bank=str(snapshot.get("bank", "")),
    )


def receipt_brief(r: Receipt | None) -> ReceiptBrief | None:
    if r is None:
        return None
    return ReceiptBrief(
        id=r.id,
        status=r.status.value,
        kind=r.kind,
        created_at=r.created_at,
        reject_reason=r.reject_reason,
    )


def order_out(
    o: Order,
    lang: str,
    *,
    promo_code: str | None = None,
    can_review: bool = False,
    payment: Payment | None = None,
    receipt: Receipt | None = None,
    receipts_allowed: bool = True,
) -> OrderOut:
    return OrderOut(
        id=o.id,
        public_id=o.public_id,
        status=o.status,
        product=product_brief(o.product, lang),
        product_name=pick(o.product_name, lang),
        price=o.price_tiyin,
        discount=o.discount_tiyin,
        total=o.total_tiyin,
        promo_code=promo_code,
        payment_method=o.payment_method,
        auto_renew=o.auto_renew,
        is_renewal=o.renewal_of_id is not None,
        expires_at=o.expires_at,
        created_at=o.created_at,
        paid_at=o.paid_at,
        delivered_at=o.delivered_at,
        can_review=can_review,
        payment=payment_out(payment) if payment else None,
        # The card is shown only while the customer may still pay.
        card=card_out(o.card_snapshot) if o.status.accepts_receipt else None,
        reject_reason=o.reject_reason,
        receipt=receipt_brief(receipt),
        amount_due=o.amount_due,
        pay_flow=o.pay_flow.value,
        receipts_allowed=receipts_allowed,
    )


class CreateOrderIn(BaseModel):
    product_id: int
    promo_code: str | None = Field(default=None, max_length=32)
    auto_renew: bool = False


class PromoIn(BaseModel):
    code: str | None = Field(default=None, max_length=32)


class PromoQuoteIn(BaseModel):
    product_id: int
    code: str = Field(max_length=32)


class PromoQuoteOut(Model):
    code: str
    price: int
    discount: int
    total: int


class CredentialsOut(Model):
    order_id: int
    public_id: str
    credentials: str
    valid_until: datetime | None


# --------------------------------------------------------------------------- account


class MeOut(Model):
    id: int
    first_name: str
    full_name: str | None
    username: str | None
    phone: str | None
    language: str
    language_selected: bool
    registered: bool
    registered_at: datetime | None
    points: int
    role: str | None


class MeIn(BaseModel):
    language: str = Field(pattern="^(uz|ru|en)$")


class ProfileOut(Model):
    me: MeOut
    purchases: int
    spent: int
    active_subscriptions: int
    invited: int


class SubscriptionOut(Model):
    id: int
    order_id: int
    product: ProductBrief
    price: int
    starts_at: datetime
    expires_at: datetime
    days_left: int
    progress: float
    auto_renew: bool
    auto_renew_available: bool


def subscription_out(v: SubscriptionView, lang: str) -> SubscriptionOut:
    s: Subscription = v.subscription
    return SubscriptionOut(
        id=s.id,
        order_id=s.order_id,
        product=product_brief(s.product, lang),
        price=s.product.price_tiyin,
        starts_at=s.starts_at,
        expires_at=s.expires_at,
        days_left=v.days_left,
        progress=v.progress,
        auto_renew=s.auto_renew,
        auto_renew_available=s.product.auto_renew_available,
    )


class AutoRenewIn(BaseModel):
    auto_renew: bool


class PrizeOut(Model):
    place: int
    title: str


class ContestOut(Model):
    id: int
    title: str
    description: str
    starts_at: datetime
    ends_at: datetime
    prizes: list[PrizeOut]


class LeaderOut(Model):
    place: int
    name: str
    points: int
    is_me: bool


class ReferralOut(Model):
    link: str
    points_total: int
    my_points: int
    my_place: int | None
    invited: int
    points_registration: int
    points_purchase: int
    contest: ContestOut | None
    leaderboard: list[LeaderOut]


def referral_out(view: ContestView, lang: str, link: str, me: int) -> ReferralOut:
    contest = None
    if view.contest is not None:
        c = view.contest
        contest = ContestOut(
            id=c.id,
            title=pick(c.title, lang),
            description=pick(c.description, lang),
            starts_at=c.starts_at,
            ends_at=c.ends_at,
            prizes=[
                PrizeOut(place=int(p.get("place", 0)), title=pick(p.get("title"), lang))
                for p in sorted(c.prizes or [], key=lambda p: int(p.get("place", 99)))
            ],
        )
    return ReferralOut(
        link=link,
        points_total=view.my_total_points,
        my_points=view.my_points,
        my_place=view.my_place,
        invited=view.invited,
        points_registration=view.points_registration,
        points_purchase=view.points_purchase,
        contest=contest,
        leaderboard=[
            LeaderOut(place=e.place, name=e.name, points=e.points, is_me=e.user_id == me)
            for e in view.leaderboard
        ],
    )


# --------------------------------------------------------------------------- community


class ReviewOut(Model):
    id: int
    rating: int
    text: str | None
    author: str
    product_name: str
    service: str
    created_at: datetime


def review_out(r: Review, lang: str) -> ReviewOut:
    return ReviewOut(
        id=r.id,
        rating=r.rating,
        text=r.text,
        author=r.user.display_name.split(" ")[0],
        product_name=pick(r.product.name, lang),
        service=r.product.service,
        created_at=r.created_at,
    )


class ServiceRatingOut(Model):
    service: str
    name: str
    rating: float | None
    count: int
    product_count: int


class ReviewIn(BaseModel):
    order_id: int
    rating: int = Field(ge=1, le=5)
    text: str | None = Field(default=None, max_length=1000)


class TicketMessageOut(Model):
    id: int
    sender: str
    text: str | None
    has_media: bool
    created_at: datetime


class TicketOut(Model):
    id: int
    status: str
    subject: str
    last_message_at: datetime
    created_at: datetime


class TicketMessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


# --------------------------------------------------------------------------- config


class ConfigOut(Model):
    brand: str
    bot_username: str
    languages: list[str]
    default_language: str
    payment_instructions: str
    receipt_max_bytes: int
    order_expiry_minutes: int
    reviews_channel_url: str
    support_username: str


class HealthOut(Model):
    status: str
    database: bool
    redis: bool
    version: str
    humo: str = "unknown"  # HUMO listener: connected | down | not_configured | ...
