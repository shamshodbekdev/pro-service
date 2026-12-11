"""SQLAlchemy ORM models.

Conventions:
* money columns end with ``_tiyin`` and are BIGINT;
* multilingual admin content is JSONB ``{"uz": ..., "ru": ..., "en": ...}``;
* enums are stored as VARCHAR with CHECK constraints (no native PG enums, which keeps
  migrations simple when values are added).
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Enum,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from pro_service.db.base import Base, I18nText, TimestampMixin
from pro_service.domain.enums import (
    AdminRole,
    BroadcastAudience,
    BroadcastStatus,
    CardType,
    ContestStatus,
    DeliveryType,
    HumoTxStatus,
    MediaType,
    MessageSender,
    OrderStatus,
    PayFlow,
    PaymentMethod,
    PaymentStatus,
    PriceMode,
    PromoKind,
    PurchaseStatus,
    ReceiptStatus,
    ReferralKind,
    ReviewStatus,
    StockStatus,
    SubscriptionStatus,
    TicketStatus,
)


def str_enum(enum_cls: type[StrEnum]) -> Enum:
    return Enum(
        enum_cls,
        native_enum=False,
        length=24,
        values_callable=lambda e: [m.value for m in e],
        validate_strings=True,
        name=enum_cls.__name__.lower(),
    )


# --------------------------------------------------------------------------- users


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    first_name: Mapped[str] = mapped_column(String(128), default="")
    last_name: Mapped[str | None] = mapped_column(String(128))
    username: Mapped[str | None] = mapped_column(String(64), index=True)
    full_name: Mapped[str | None] = mapped_column(String(128))
    phone: Mapped[str | None] = mapped_column(String(32))
    language: Mapped[str] = mapped_column(String(2), default="uz")
    language_selected: Mapped[bool] = mapped_column(Boolean, default=False)
    referrer_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    points: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    is_banned: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    bot_blocked: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    registered_at: Mapped[datetime | None] = mapped_column()
    last_seen_at: Mapped[datetime | None] = mapped_column()

    @property
    def is_registered(self) -> bool:
        return self.registered_at is not None

    @property
    def display_name(self) -> str:
        return (
            self.full_name
            or " ".join(p for p in (self.first_name, self.last_name) if p)
            or str(self.id)
        )


class Admin(TimestampMixin, Base):
    __tablename__ = "admins"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[AdminRole] = mapped_column(str_enum(AdminRole))
    added_by: Mapped[int | None] = mapped_column(BigInteger)

    user: Mapped[User] = relationship(lazy="joined")


# --------------------------------------------------------------------------- catalog


class Category(TimestampMixin, Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[I18nText] = mapped_column(JSONB)
    emoji: Mapped[str] = mapped_column(String(16), default="📦")
    custom_emoji_id: Mapped[str | None] = mapped_column(String(32))
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    # Markup for products of this category (overrides the global default; ADR-0017).
    markup_percent: Mapped[float | None] = mapped_column(Numeric(7, 2, asdecimal=False))

    products: Mapped[list[Product]] = relationship(back_populates="category")


class Product(TimestampMixin, Base):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("price_tiyin >= 0", name="price_non_negative"),
        CheckConstraint("duration_days > 0", name="duration_positive"),
        Index("ix_products_category_position", "category_id", "position"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id", ondelete="RESTRICT"))
    slug: Mapped[str] = mapped_column(String(96), unique=True)
    service: Mapped[str] = mapped_column(String(48), index=True)  # logo key, e.g. "canva"
    name: Mapped[I18nText] = mapped_column(JSONB)
    short_description: Mapped[I18nText] = mapped_column(JSONB, default=dict)
    description: Mapped[I18nText] = mapped_column(JSONB, default=dict)
    image_path: Mapped[str | None] = mapped_column(String(255))
    emoji: Mapped[str] = mapped_column(String(16), default="⭐")
    custom_emoji_id: Mapped[str | None] = mapped_column(String(32))
    duration_days: Mapped[int] = mapped_column(Integer)
    price_tiyin: Mapped[int] = mapped_column(BigInteger)
    old_price_tiyin: Mapped[int | None] = mapped_column(BigInteger)
    tags: Mapped[list[str]] = mapped_column(ARRAY(String(32)), default=list, server_default="{}")
    is_popular: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    auto_renew_available: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    sold_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    low_stock_threshold: Mapped[int] = mapped_column(Integer, default=3, server_default="3")
    delivery_type: Mapped[DeliveryType] = mapped_column(
        str_enum(DeliveryType), default=DeliveryType.STOCK, server_default="stock"
    )
    # Bitrefill link (delivery_type = bitrefill): product, and a package or a ranged value.
    bitrefill_product_id: Mapped[str | None] = mapped_column(String(128))
    bitrefill_package_id: Mapped[str | None] = mapped_column(String(160))
    bitrefill_value: Mapped[str | None] = mapped_column(String(32))
    bitrefill_name: Mapped[str | None] = mapped_column(String(160))
    bitrefill_cost: Mapped[str | None] = mapped_column(String(32))  # in the account currency
    bitrefill_currency: Mapped[str | None] = mapped_column(String(8))
    bitrefill_packages: Mapped[list[Any]] = mapped_column(
        JSONB, default=list, server_default="[]"
    )  # last synced package list: [{"id", "value", "price"}]
    # Pricing engine (ADR-0017)
    price_mode: Mapped[PriceMode] = mapped_column(
        str_enum(PriceMode), default=PriceMode.MANUAL, server_default="manual"
    )
    markup_percent: Mapped[float | None] = mapped_column(Numeric(7, 2, asdecimal=False))
    # Cost for stock/manual products, typed by an admin ("USD" or "UZS").
    cost_amount: Mapped[str | None] = mapped_column(String(32))
    cost_currency: Mapped[str | None] = mapped_column(String(8))
    provider_available: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    provider_synced_at: Mapped[datetime | None] = mapped_column()
    provider_error: Mapped[str | None] = mapped_column(String(64))
    price_updated_at: Mapped[datetime | None] = mapped_column()
    unprofitable_since: Mapped[datetime | None] = mapped_column()

    category: Mapped[Category] = relationship(back_populates="products", lazy="joined")

    @property
    def discount_percent(self) -> int:
        if self.old_price_tiyin and self.old_price_tiyin > self.price_tiyin:
            return round((1 - self.price_tiyin / self.old_price_tiyin) * 100)
        return 0


class StockItem(TimestampMixin, Base):
    __tablename__ = "stock_items"
    __table_args__ = (
        Index("ix_stock_items_product_status", "product_id", "status"),
        UniqueConstraint("product_id", "payload_hash", name="uq_stock_items_product_payload"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"))
    payload_enc: Mapped[bytes] = mapped_column(LargeBinary)
    payload_hash: Mapped[str] = mapped_column(String(64))  # sha256, detects duplicates
    status: Mapped[StockStatus] = mapped_column(
        str_enum(StockStatus), default=StockStatus.AVAILABLE
    )
    order_id: Mapped[int | None] = mapped_column(
        ForeignKey("orders.id", ondelete="SET NULL"), unique=True
    )
    added_by: Mapped[int | None] = mapped_column(BigInteger)
    sold_at: Mapped[datetime | None] = mapped_column()


class Banner(TimestampMixin, Base):
    __tablename__ = "banners"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[I18nText] = mapped_column(JSONB)
    subtitle: Mapped[I18nText] = mapped_column(JSONB, default=dict)
    image_path: Mapped[str | None] = mapped_column(String(255))
    gradient: Mapped[str] = mapped_column(String(64), default="from-violet-600 to-indigo-600")
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"))
    link: Mapped[str | None] = mapped_column(String(255))
    position: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


# --------------------------------------------------------------------------- promo


class PromoCode(TimestampMixin, Base):
    __tablename__ = "promo_codes"
    __table_args__ = (
        CheckConstraint("value > 0", name="value_positive"),
        CheckConstraint("kind <> 'percent' OR value <= 100", name="percent_max_100"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    kind: Mapped[PromoKind] = mapped_column(str_enum(PromoKind))
    value: Mapped[int] = mapped_column(BigInteger)  # percent or tiyin
    max_uses: Mapped[int | None] = mapped_column(Integer)
    per_user_limit: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    used_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    min_order_tiyin: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    starts_at: Mapped[datetime | None] = mapped_column()
    expires_at: Mapped[datetime | None] = mapped_column()
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    created_by: Mapped[int | None] = mapped_column(BigInteger)

    products: Mapped[list[Product]] = relationship(secondary="promo_code_products", lazy="selectin")


class PromoCodeProduct(Base):
    __tablename__ = "promo_code_products"

    promo_code_id: Mapped[int] = mapped_column(
        ForeignKey("promo_codes.id", ondelete="CASCADE"), primary_key=True
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), primary_key=True
    )


class PromoRedemption(TimestampMixin, Base):
    __tablename__ = "promo_redemptions"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    promo_code_id: Mapped[int] = mapped_column(
        ForeignKey("promo_codes.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), unique=True)


# --------------------------------------------------------------------------- orders

# Orders that may still receive their transfer (see uq_orders_auto_amount).
AUTO_AMOUNT_OPEN = (
    "auto_card_id IS NOT NULL AND status IN ('awaiting_payment', 'pending_review', 'rejected')"
)


class Order(TimestampMixin, Base):
    __tablename__ = "orders"
    __table_args__ = (
        Index("ix_orders_user_created", "user_id", "created_at"),
        Index("ix_orders_status_expires", "status", "expires_at"),
        CheckConstraint("total_tiyin >= 0", name="total_non_negative"),
        # One open automatic order per (card, exact amount): the listener matches on it.
        Index(
            "uq_orders_auto_amount",
            "auto_card_id",
            "pay_tiyin",
            unique=True,
            postgresql_where=text(AUTO_AMOUNT_OPEN),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="RESTRICT"))
    promo_code_id: Mapped[int | None] = mapped_column(
        ForeignKey("promo_codes.id", ondelete="SET NULL")
    )
    # Subscription being renewed (no FK: subscriptions already reference orders).
    renewal_of_id: Mapped[int | None] = mapped_column(BigInteger, index=True)
    price_tiyin: Mapped[int] = mapped_column(BigInteger)
    discount_tiyin: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    total_tiyin: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[OrderStatus] = mapped_column(
        str_enum(OrderStatus), default=OrderStatus.AWAITING_PAYMENT, index=True
    )
    payment_method: Mapped[PaymentMethod | None] = mapped_column(str_enum(PaymentMethod))
    auto_renew: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    expires_at: Mapped[datetime] = mapped_column()
    paid_at: Mapped[datetime | None] = mapped_column()
    delivered_at: Mapped[datetime | None] = mapped_column()
    cancelled_at: Mapped[datetime | None] = mapped_column()
    refunded_at: Mapped[datetime | None] = mapped_column()
    admin_note: Mapped[str | None] = mapped_column(Text)
    # Snapshot of the product name at purchase time (product can be renamed later).
    product_name: Mapped[I18nText] = mapped_column(JSONB)
    bot_message_id: Mapped[int | None] = mapped_column(BigInteger)
    # The card shown to the customer, frozen at order time (cards can be edited later).
    card_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # What the customer received (stock item, Bitrefill code or admin text), Fernet-encrypted.
    delivery_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    reviewed_by: Mapped[int | None] = mapped_column(BigInteger)
    reviewed_at: Mapped[datetime | None] = mapped_column()
    reject_reason: Mapped[str | None] = mapped_column(Text)
    attention_reason: Mapped[str | None] = mapped_column(String(48))
    # Payment (ADR-0018): the exact amount to transfer (total + unique offset for HUMO auto)
    # and, for automatic orders, the card it must arrive on. (auto_card_id, pay_tiyin) is
    # unique among orders that can still be paid.
    pay_flow: Mapped[PayFlow] = mapped_column(
        str_enum(PayFlow), default=PayFlow.RECEIPT, server_default="receipt"
    )
    pay_tiyin: Mapped[int | None] = mapped_column(BigInteger)
    auto_card_id: Mapped[int | None] = mapped_column(
        ForeignKey("payment_cards.id", ondelete="SET NULL")
    )
    # Provider cost when the order was created (Bitrefill price check before buying).
    cost_amount: Mapped[str | None] = mapped_column(String(32))
    cost_currency: Mapped[str | None] = mapped_column(String(8))

    user: Mapped[User] = relationship(lazy="joined")
    product: Mapped[Product] = relationship(lazy="joined")

    @property
    def public_id(self) -> str:
        return f"BOT-{self.id}"

    @property
    def amount_due(self) -> int:
        """What the customer must transfer, in tiyin."""
        return self.pay_tiyin if self.pay_tiyin is not None else self.total_tiyin


class PaymentCard(TimestampMixin, Base):
    """A card customers transfer money to (ADR-0015)."""

    __tablename__ = "payment_cards"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    number: Mapped[str] = mapped_column(String(32))  # digits only
    holder_name: Mapped[str] = mapped_column(String(128))
    card_type: Mapped[CardType] = mapped_column(str_enum(CardType), default=CardType.HUMO)
    bank: Mapped[str] = mapped_column(String(64), default="", server_default="")
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    last_used_at: Mapped[datetime | None] = mapped_column()
    label: Mapped[str] = mapped_column(String(64), default="", server_default="")
    # Watched by the HUMO listener: payments to it are confirmed automatically.
    auto_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")

    @property
    def last4(self) -> str:
        return self.number[-4:]

    @property
    def masked(self) -> str:
        return f"•••• {self.number[-4:]}" if len(self.number) >= 4 else "••••"

    def snapshot(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "number": self.number,
            "holder_name": self.holder_name,
            "card_type": self.card_type.value,
            "bank": self.bank,
        }


class Receipt(TimestampMixin, Base):
    """A payment receipt (photo or PDF) sent by the customer for an order."""

    __tablename__ = "receipts"
    __table_args__ = (Index("ix_receipts_status_created", "status", "created_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    status: Mapped[ReceiptStatus] = mapped_column(
        str_enum(ReceiptStatus), default=ReceiptStatus.PENDING
    )
    kind: Mapped[str] = mapped_column(String(16))  # photo | document
    file_id: Mapped[str | None] = mapped_column(String(256))  # Telegram file id, once known
    file_path: Mapped[str | None] = mapped_column(
        String(255)
    )  # local copy under RECEIPT_DIR (never public)
    file_name: Mapped[str | None] = mapped_column(String(128))
    mime_type: Mapped[str | None] = mapped_column(String(64))
    reviewed_by: Mapped[int | None] = mapped_column(BigInteger)
    reviewed_at: Mapped[datetime | None] = mapped_column()
    reject_reason: Mapped[str | None] = mapped_column(Text)
    reminded_at: Mapped[datetime | None] = mapped_column()
    # Admin chat messages that show this receipt: [[chat_id, message_id], ...]
    admin_messages: Mapped[list[Any]] = mapped_column(JSONB, default=list, server_default="[]")

    order: Mapped[Order] = relationship(lazy="joined")


class BitrefillPurchase(TimestampMixin, Base):
    """Exactly one Bitrefill purchase per order (ADR-0016): the row exists before the call."""

    __tablename__ = "bitrefill_purchases"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), unique=True)
    product_id: Mapped[str] = mapped_column(String(128))
    package_id: Mapped[str | None] = mapped_column(String(160))
    value: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[PurchaseStatus] = mapped_column(
        str_enum(PurchaseStatus), default=PurchaseStatus.CREATING
    )
    invoice_id: Mapped[str | None] = mapped_column(String(128), unique=True)
    bitrefill_order_ids: Mapped[list[str]] = mapped_column(
        ARRAY(String(128)), default=list, server_default="{}"
    )
    invoice_status: Mapped[str | None] = mapped_column(String(32))
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    polls: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_error: Mapped[str | None] = mapped_column(Text)
    raw_enc: Mapped[bytes | None] = mapped_column(LargeBinary)  # API answers, encrypted
    next_poll_at: Mapped[datetime | None] = mapped_column(index=True)
    completed_at: Mapped[datetime | None] = mapped_column()


class Payment(TimestampMixin, Base):
    __tablename__ = "payments"
    __table_args__ = (
        UniqueConstraint("provider", "external_id", name="uq_payments_provider_external"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(16))  # manual | payme | click
    method: Mapped[PaymentMethod] = mapped_column(str_enum(PaymentMethod))
    external_id: Mapped[str] = mapped_column(String(128))
    amount_tiyin: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[PaymentStatus] = mapped_column(
        str_enum(PaymentStatus), default=PaymentStatus.CREATED
    )
    pay_url: Mapped[str | None] = mapped_column(String(512))
    raw: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    completed_at: Mapped[datetime | None] = mapped_column()


class Subscription(TimestampMixin, Base):
    __tablename__ = "subscriptions"
    __table_args__ = (Index("ix_subscriptions_status_expires", "status", "expires_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="RESTRICT"))
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), unique=True)
    status: Mapped[SubscriptionStatus] = mapped_column(
        str_enum(SubscriptionStatus), default=SubscriptionStatus.ACTIVE
    )
    starts_at: Mapped[datetime] = mapped_column()
    expires_at: Mapped[datetime] = mapped_column()
    auto_renew: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    reminded_3d: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    reminded_1d: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    renewed_by_order_id: Mapped[int | None] = mapped_column(BigInteger)

    product: Mapped[Product] = relationship(lazy="joined")


# --------------------------------------------------------------------------- reviews


class Review(TimestampMixin, Base):
    __tablename__ = "reviews"
    __table_args__ = (
        CheckConstraint("rating BETWEEN 1 AND 5", name="rating_range"),
        Index("ix_reviews_product_status", "product_id", "status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"))
    rating: Mapped[int] = mapped_column(SmallInteger)
    text: Mapped[str | None] = mapped_column(Text)
    status: Mapped[ReviewStatus] = mapped_column(
        str_enum(ReviewStatus), default=ReviewStatus.PENDING
    )
    moderated_by: Mapped[int | None] = mapped_column(BigInteger)
    moderated_at: Mapped[datetime | None] = mapped_column()
    channel_message_id: Mapped[int | None] = mapped_column(BigInteger)

    user: Mapped[User] = relationship(lazy="joined")
    product: Mapped[Product] = relationship(lazy="joined")


# --------------------------------------------------------------------------- referral / contest


class Contest(TimestampMixin, Base):
    __tablename__ = "contests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[I18nText] = mapped_column(JSONB)
    description: Mapped[I18nText] = mapped_column(JSONB, default=dict)
    prizes: Mapped[list[Any]] = mapped_column(JSONB, default=list)  # [{"place":1,"title":{...}}]
    starts_at: Mapped[datetime] = mapped_column()
    ends_at: Mapped[datetime] = mapped_column()
    status: Mapped[ContestStatus] = mapped_column(
        str_enum(ContestStatus), default=ContestStatus.DRAFT
    )


class ReferralEvent(TimestampMixin, Base):
    __tablename__ = "referral_events"
    __table_args__ = (
        # One "registered" award per invited user, one "purchase" award per order.
        Index(
            "uq_referral_registered_once",
            "referee_id",
            unique=True,
            postgresql_where=text("kind = 'registered'"),
        ),
        Index(
            "uq_referral_purchase_order",
            "order_id",
            unique=True,
            postgresql_where=text("kind = 'purchase'"),
        ),
        Index("ix_referral_events_referrer_created", "referrer_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    referrer_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    referee_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[ReferralKind] = mapped_column(str_enum(ReferralKind))
    points: Mapped[int] = mapped_column(Integer)
    order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id", ondelete="SET NULL"))
    contest_id: Mapped[int | None] = mapped_column(ForeignKey("contests.id", ondelete="SET NULL"))
    note: Mapped[str | None] = mapped_column(String(255))
    created_by: Mapped[int | None] = mapped_column(BigInteger)


# --------------------------------------------------------------------------- support


class SupportTicket(TimestampMixin, Base):
    __tablename__ = "support_tickets"
    __table_args__ = (Index("ix_support_tickets_status_updated", "status", "updated_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    status: Mapped[TicketStatus] = mapped_column(str_enum(TicketStatus), default=TicketStatus.OPEN)
    subject: Mapped[str] = mapped_column(String(128), default="")
    assigned_admin_id: Mapped[int | None] = mapped_column(BigInteger)
    order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id", ondelete="SET NULL"))
    last_message_at: Mapped[datetime] = mapped_column(server_default=func.now())

    user: Mapped[User] = relationship(lazy="joined")
    messages: Mapped[list[TicketMessage]] = relationship(
        back_populates="ticket", order_by="TicketMessage.id", lazy="raise"
    )


class TicketMessage(TimestampMixin, Base):
    __tablename__ = "ticket_messages"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    ticket_id: Mapped[int] = mapped_column(
        ForeignKey("support_tickets.id", ondelete="CASCADE"), index=True
    )
    sender: Mapped[MessageSender] = mapped_column(str_enum(MessageSender))
    author_id: Mapped[int] = mapped_column(BigInteger)
    text: Mapped[str | None] = mapped_column(Text)
    media_type: Mapped[MediaType] = mapped_column(str_enum(MediaType), default=MediaType.NONE)
    media_file_id: Mapped[str | None] = mapped_column(String(256))

    ticket: Mapped[SupportTicket] = relationship(back_populates="messages")


# --------------------------------------------------------------------------- broadcast


class Broadcast(TimestampMixin, Base):
    __tablename__ = "broadcasts"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    created_by: Mapped[int] = mapped_column(BigInteger)
    text: Mapped[str] = mapped_column(Text, default="")
    media_type: Mapped[MediaType] = mapped_column(str_enum(MediaType), default=MediaType.NONE)
    media_file_id: Mapped[str | None] = mapped_column(String(256))
    media_path: Mapped[str | None] = mapped_column(String(255))
    buttons: Mapped[list[Any]] = mapped_column(JSONB, default=list)  # [{"text":..,"url":..}]
    audience: Mapped[BroadcastAudience] = mapped_column(
        str_enum(BroadcastAudience), default=BroadcastAudience.ALL
    )
    audience_language: Mapped[str | None] = mapped_column(String(2))
    status: Mapped[BroadcastStatus] = mapped_column(
        str_enum(BroadcastStatus), default=BroadcastStatus.DRAFT
    )
    scheduled_at: Mapped[datetime | None] = mapped_column()
    started_at: Mapped[datetime | None] = mapped_column()
    finished_at: Mapped[datetime | None] = mapped_column()
    total: Mapped[int] = mapped_column(Integer, default=0)
    sent: Mapped[int] = mapped_column(Integer, default=0)
    blocked: Mapped[int] = mapped_column(Integer, default=0)
    failed: Mapped[int] = mapped_column(Integer, default=0)
    last_user_id: Mapped[int | None] = mapped_column(BigInteger)  # resume cursor


# --------------------------------------------------------------------------- settings / misc


class PriceChange(Base):
    """Price history of a product: cost, rate and selling price after each change."""

    __tablename__ = "price_changes"
    __table_args__ = (Index("ix_price_changes_product", "product_id", "created_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"))
    reason: Mapped[str] = mapped_column(String(32))  # sync | rate | admin | bulk | link
    admin_id: Mapped[int | None] = mapped_column(BigInteger)
    cost: Mapped[str | None] = mapped_column(String(32))
    cost_currency: Mapped[str | None] = mapped_column(String(8))
    rate: Mapped[str | None] = mapped_column(String(32))
    cost_tiyin: Mapped[int | None] = mapped_column(BigInteger)
    old_price_tiyin: Mapped[int | None] = mapped_column(BigInteger)
    price_tiyin: Mapped[int] = mapped_column(BigInteger)
    mode: Mapped[str] = mapped_column(String(16))
    markup_percent: Mapped[float | None] = mapped_column(Numeric(7, 2, asdecimal=False))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class ExchangeRate(Base):
    """Official Central Bank of Uzbekistan rates: so'm for one unit of ``currency``."""

    __tablename__ = "exchange_rates"

    currency: Mapped[str] = mapped_column(String(8), primary_key=True)
    rate: Mapped[str] = mapped_column(String(32))  # decimal string, per 1 unit
    rate_date: Mapped[str] = mapped_column(String(16))  # as published, e.g. 11.12.2026
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())


class HumoAccount(TimestampMixin, Base):
    """The Telegram account that receives @HUMOcardbot notifications (one row)."""

    __tablename__ = "humo_accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    api_id: Mapped[int] = mapped_column(Integer)
    api_hash_enc: Mapped[bytes] = mapped_column(LargeBinary)
    phone_masked: Mapped[str] = mapped_column(String(32))
    session_enc: Mapped[bytes | None] = mapped_column(LargeBinary)  # Telethon StringSession
    tg_user_id: Mapped[int | None] = mapped_column(BigInteger)
    account_name: Mapped[str] = mapped_column(String(128), default="", server_default="")
    connected_at: Mapped[datetime | None] = mapped_column()
    connected_by: Mapped[int | None] = mapped_column(BigInteger)


class HumoTransaction(TimestampMixin, Base):
    """An incoming transfer reported by @HUMOcardbot (ADR-0018).

    ``dedup_key`` (account + Telegram message id) is unique, so one notification is
    stored once and can pay at most one order.
    """

    __tablename__ = "humo_transactions"
    __table_args__ = (Index("ix_humo_tx_status_created", "status", "created_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    dedup_key: Mapped[str] = mapped_column(String(64), unique=True)
    message_id: Mapped[int | None] = mapped_column(BigInteger)
    amount_tiyin: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(8))
    card_last4: Mapped[str] = mapped_column(String(4), index=True)
    card_id: Mapped[int | None] = mapped_column(ForeignKey("payment_cards.id", ondelete="SET NULL"))
    description: Mapped[str | None] = mapped_column(String(128))
    performed_at: Mapped[datetime | None] = mapped_column()  # UTC
    raw_enc: Mapped[bytes | None] = mapped_column(LargeBinary)  # full text (has the balance)
    status: Mapped[HumoTxStatus] = mapped_column(
        str_enum(HumoTxStatus), default=HumoTxStatus.NEW, index=True
    )
    reason: Mapped[str | None] = mapped_column(String(32))  # why unmatched
    order_id: Mapped[int | None] = mapped_column(
        ForeignKey("orders.id", ondelete="SET NULL"), index=True
    )
    suggested_order_id: Mapped[int | None] = mapped_column(BigInteger)
    handled_by: Mapped[int | None] = mapped_column(BigInteger)
    handled_at: Mapped[datetime | None] = mapped_column()
    note: Mapped[str | None] = mapped_column(String(255))


class Setting(TimestampMixin, Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[Any] = mapped_column(JSONB)
    updated_by: Mapped[int | None] = mapped_column(BigInteger)


class RequiredChannel(TimestampMixin, Base):
    __tablename__ = "required_channels"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    title: Mapped[str] = mapped_column(String(128))
    invite_url: Mapped[str] = mapped_column(String(255))
    position: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class EmojiEntry(TimestampMixin, Base):
    __tablename__ = "emoji_registry"

    key: Mapped[str] = mapped_column(String(48), primary_key=True)
    custom_emoji_id: Mapped[str | None] = mapped_column(String(32))
    fallback: Mapped[str] = mapped_column(String(16))
    description: Mapped[str] = mapped_column(String(128), default="")


class AuditLog(Base):
    __tablename__ = "audit_log"
    __table_args__ = (Index("ix_audit_log_created", "created_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    admin_id: Mapped[int] = mapped_column(BigInteger, index=True)
    action: Mapped[str] = mapped_column(String(64))
    entity: Mapped[str] = mapped_column(String(32))
    entity_id: Mapped[str | None] = mapped_column(String(64))
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
