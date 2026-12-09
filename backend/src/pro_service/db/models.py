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
    ContestStatus,
    MediaType,
    MessageSender,
    OrderStatus,
    PaymentMethod,
    PaymentStatus,
    PromoKind,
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


class Order(TimestampMixin, Base):
    __tablename__ = "orders"
    __table_args__ = (
        Index("ix_orders_user_created", "user_id", "created_at"),
        Index("ix_orders_status_expires", "status", "expires_at"),
        CheckConstraint("total_tiyin >= 0", name="total_non_negative"),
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
        str_enum(OrderStatus), default=OrderStatus.PENDING, index=True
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

    user: Mapped[User] = relationship(lazy="joined")
    product: Mapped[Product] = relationship(lazy="joined")

    @property
    def public_id(self) -> str:
        return f"BOT-{self.id}"


class Payment(TimestampMixin, Base):
    __tablename__ = "payments"
    __table_args__ = (
        UniqueConstraint("provider", "external_id", name="uq_payments_provider_external"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(16))  # demo | payme | click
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
