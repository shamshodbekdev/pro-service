"""Promo code validation and discount calculation."""

from __future__ import annotations

from dataclasses import dataclass

from pro_service.core.exceptions import PromoError
from pro_service.db.base import utcnow
from pro_service.db.models import Product, PromoCode
from pro_service.db.uow import UnitOfWork
from pro_service.domain.enums import PromoKind
from pro_service.domain.values import Money


@dataclass(frozen=True, slots=True)
class PromoQuote:
    promo: PromoCode
    price: Money
    discount: Money

    @property
    def total(self) -> Money:
        return self.price - self.discount


def compute_discount(promo: PromoCode, price: Money) -> Money:
    """Discount for ``price``; never more than the price itself (total ≥ 0)."""
    is_percent = promo.kind is PromoKind.PERCENT
    discount = price.percent(promo.value) if is_percent else Money(promo.value)
    return discount if discount <= price else price


async def quote_promo(uow: UnitOfWork, code: str, *, product: Product, user_id: int) -> PromoQuote:
    """Validate ``code`` for this user and product. Raises :class:`PromoError`."""
    code = (code or "").strip()
    if not code or len(code) > 32:
        raise PromoError("promo_invalid")
    promo = await uow.promo.by_code(code)
    now = utcnow()
    if (
        promo is None
        or not promo.is_active
        or (promo.starts_at and promo.starts_at > now)
        or (promo.expires_at and promo.expires_at <= now)
    ):
        raise PromoError("promo_invalid")
    if promo.max_uses is not None and promo.used_count >= promo.max_uses:
        raise PromoError("promo_limit")
    if promo.per_user_limit and (
        await uow.promo.user_redemptions(promo.id, user_id) >= promo.per_user_limit
    ):
        raise PromoError("promo_limit")
    if promo.products and product.id not in {p.id for p in promo.products}:
        raise PromoError("promo_not_applicable")
    price = Money(product.price_tiyin)
    if promo.min_order_tiyin and price.tiyin < promo.min_order_tiyin:
        raise PromoError("promo_min_amount", amount=Money(promo.min_order_tiyin).format())
    return PromoQuote(promo=promo, price=price, discount=compute_discount(promo, price))
