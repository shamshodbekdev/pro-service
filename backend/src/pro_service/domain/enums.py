from __future__ import annotations

from enum import StrEnum


class Language(StrEnum):
    UZ = "uz"
    RU = "ru"
    EN = "en"

    @classmethod
    def parse(cls, value: str | None, default: Language | None = None) -> Language:
        if value:
            code = value.lower().split("-")[0]
            for lang in cls:
                if lang.value == code:
                    return lang
        return default or cls.UZ


class AdminRole(StrEnum):
    SUPER_ADMIN = "super_admin"
    ADMIN = "admin"
    SUPPORT = "support"

    @property
    def rank(self) -> int:
        return {AdminRole.SUPPORT: 1, AdminRole.ADMIN: 2, AdminRole.SUPER_ADMIN: 3}[self]


class OrderStatus(StrEnum):
    PENDING = "pending"
    PAID = "paid"
    DELIVERED = "delivered"
    EXPIRED = "expired"
    CANCELLED = "cancelled"
    REFUNDED = "refunded"

    @property
    def is_final(self) -> bool:
        return self in {
            OrderStatus.DELIVERED,
            OrderStatus.EXPIRED,
            OrderStatus.CANCELLED,
            OrderStatus.REFUNDED,
        }


class PaymentMethod(StrEnum):
    PAYME = "payme"
    CLICK = "click"


class PaymentStatus(StrEnum):
    CREATED = "created"
    SUCCEEDED = "succeeded"
    CANCELLED = "cancelled"
    REFUNDED = "refunded"


class StockStatus(StrEnum):
    AVAILABLE = "available"
    RESERVED = "reserved"
    SOLD = "sold"


class SubscriptionStatus(StrEnum):
    ACTIVE = "active"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


class PromoKind(StrEnum):
    PERCENT = "percent"
    FIXED = "fixed"


class ReviewStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class TicketStatus(StrEnum):
    OPEN = "open"
    ANSWERED = "answered"
    CLOSED = "closed"


class MessageSender(StrEnum):
    USER = "user"
    ADMIN = "admin"


class ReferralKind(StrEnum):
    REGISTERED = "registered"
    PURCHASE = "purchase"
    ADJUSTMENT = "adjustment"


class ContestStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    FINISHED = "finished"


class BroadcastStatus(StrEnum):
    DRAFT = "draft"
    SCHEDULED = "scheduled"
    RUNNING = "running"
    DONE = "done"
    CANCELLED = "cancelled"
    FAILED = "failed"


class BroadcastAudience(StrEnum):
    ALL = "all"
    LANGUAGE = "language"
    BUYERS = "buyers"
    NON_BUYERS = "non_buyers"


class MediaType(StrEnum):
    NONE = "none"
    PHOTO = "photo"
    VIDEO = "video"
