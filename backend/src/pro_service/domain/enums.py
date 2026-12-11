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
    """Order lifecycle (ADR-0015).

    awaiting_payment → pending_review → paid → delivering → delivered, with the side
    exits rejected (receipt refused, a new one can be sent), expired, cancelled,
    needs_attention (delivery failed, an admin decides) and refunded.
    """

    AWAITING_PAYMENT = "awaiting_payment"
    PENDING_REVIEW = "pending_review"
    PAID = "paid"
    DELIVERING = "delivering"
    DELIVERED = "delivered"
    REJECTED = "rejected"
    EXPIRED = "expired"
    CANCELLED = "cancelled"
    NEEDS_ATTENTION = "needs_attention"
    REFUNDED = "refunded"

    @property
    def is_final(self) -> bool:
        return self in {
            OrderStatus.DELIVERED,
            OrderStatus.EXPIRED,
            OrderStatus.CANCELLED,
            OrderStatus.REFUNDED,
        }

    @property
    def accepts_receipt(self) -> bool:
        """The customer may (re)send a payment receipt."""
        return self in {OrderStatus.AWAITING_PAYMENT, OrderStatus.REJECTED}

    @property
    def is_paid(self) -> bool:
        """Money was confirmed by an admin (counts as revenue)."""
        return self in {
            OrderStatus.PAID,
            OrderStatus.DELIVERING,
            OrderStatus.DELIVERED,
            OrderStatus.NEEDS_ATTENTION,
        }


PAID_STATUSES = (
    OrderStatus.PAID,
    OrderStatus.DELIVERING,
    OrderStatus.DELIVERED,
    OrderStatus.NEEDS_ATTENTION,
)
OPEN_STATUSES = (OrderStatus.AWAITING_PAYMENT, OrderStatus.REJECTED)


class PaymentMethod(StrEnum):
    CARD = "card"  # manual transfer to a card, confirmed by an admin
    PAYME = "payme"
    CLICK = "click"


class DeliveryType(StrEnum):
    STOCK = "stock"  # one item from the encrypted stock
    BITREFILL = "bitrefill"  # bought through the Bitrefill API on approval
    MANUAL = "manual"  # an admin types the credentials


class CardType(StrEnum):
    HUMO = "humo"
    UZCARD = "uzcard"
    VISA = "visa"
    MASTERCARD = "mastercard"
    OTHER = "other"


class PriceMode(StrEnum):
    """How a product's selling price is set (pricing engine, ADR-0017)."""

    MARKUP = "markup"  # cost in so'm × (1 + markup %), recalculated when cost or rate moves
    MANUAL = "manual"  # the admin's exact price; never changed automatically


class PayFlow(StrEnum):
    """How an order's payment is confirmed (ADR-0018)."""

    AUTO = "auto"  # HUMO notification with the unique amount; no admin needed
    RECEIPT = "receipt"  # the customer sends a receipt, an admin approves it


class HumoTxStatus(StrEnum):
    """One incoming HUMO transfer as the listener saw it."""

    NEW = "new"  # stored by the listener, not matched yet
    MATCHED = "matched"  # paid an order automatically
    UNMATCHED = "unmatched"  # no order: waits for an admin
    ATTACHED = "attached"  # an admin attached it to an order
    IGNORED = "ignored"  # an admin dismissed it (not a customer payment)
    REFUNDED = "refunded"  # an admin sent the money back


class ReceiptStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"  # the order was closed before anyone reviewed it


class PurchaseStatus(StrEnum):
    """Our view of one Bitrefill purchase (one per order)."""

    CREATING = "creating"  # POST /invoices sent, answer not stored yet: outcome unknown
    PENDING = "pending"  # invoice exists, waiting for Bitrefill to deliver
    COMPLETE = "complete"
    FAILED = "failed"  # definitely not bought (or refunded by Bitrefill): safe to retry
    UNCERTAIN = "uncertain"  # may have been bought: an admin must check before retrying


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
