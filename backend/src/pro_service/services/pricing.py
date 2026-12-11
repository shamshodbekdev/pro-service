"""Pricing engine (ADR-0017): provider cost × exchange rate → selling price.

* **Cost** of a product: the Bitrefill package price (in the Bitrefill account currency),
  or a cost an admin typed for stock/manual products (in USD or so'm).
* **Cost in so'm** = cost × rate × (1 + buffer %). Rates come from the Central Bank of
  Uzbekistan (``fx_mode=auto``) or are typed by an admin (``manual``).
* **Selling price**: ``markup`` mode = cost in so'm × (1 + markup %), rounded up by the
  rounding rule and never below the minimum profit; ``manual`` mode = the admin's price,
  never changed automatically. Markup: product override, else category, else default.
* A manual price that falls below cost + minimum profit (cost or rate went up) is marked
  ``unprofitable_since`` and super admins are told once.

The engine is the only writer of ``products.price_tiyin`` after an admin edit, so the
bot and the Mini App always sell at the engine's price.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import ROUND_CEILING, Decimal, InvalidOperation

from pro_service.core.exceptions import NotFoundError, ValidationError
from pro_service.core.logging import get_logger
from pro_service.db.base import utcnow
from pro_service.db.models import Category, PriceChange, Product
from pro_service.db.uow import UnitOfWork, UowFactory
from pro_service.domain.enums import DeliveryType, PriceMode
from pro_service.services.settings import RuntimeSettings, SettingsService

log = get_logger(__name__)

UZS = "UZS"
COST_CURRENCIES = ("USD", UZS)  # what an admin may type a manual cost in


def dec(value: object) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return result if result.is_finite() else None


# --------------------------------------------------------------------------- rates


@dataclass(frozen=True, slots=True)
class Rates:
    """So'm for one unit of each currency, plus the safety buffer."""

    values: dict[str, Decimal]
    source: str  # auto | manual
    buffer_percent: Decimal = Decimal(0)
    updated_at: datetime | None = None
    rate_date: str | None = None

    def rate(self, currency: str | None) -> Decimal | None:
        if not currency:
            return None
        code = currency.upper()
        if code in (UZS, "SUM", "SO'M"):
            return Decimal(1)
        return self.values.get(code)


def cost_in_tiyin(cost: Decimal, currency: str, rates: Rates) -> int | None:
    """Cost in tiyin, rounded up. Foreign currencies get the buffer; so'm does not."""
    rate = rates.rate(currency)
    if rate is None:
        return None
    if currency.upper() == UZS:
        return int((cost * 100).to_integral_value(ROUND_CEILING))
    uzs = cost * rate * (1 + rates.buffer_percent / 100)
    return int((uzs * 100).to_integral_value(ROUND_CEILING))


# --------------------------------------------------------------------------- rules


def round_price(tiyin: int, settings: RuntimeSettings) -> int:
    """Round up to whole so'm, then to the step, then to the «nice» ending."""
    som = math.ceil(tiyin / 100)
    step = settings.price_rounding
    if step > 0:
        som = math.ceil(som / step) * step
    ending = settings.price_ending
    if ending > 0:
        block = 10 ** len(str(ending))
        som = math.ceil((som - ending) / block) * block + ending
    return som * 100


def min_price_tiyin(cost_tiyin: int, settings: RuntimeSettings) -> int:
    """Cost plus the larger of the minimum profit in so'm and in percent."""
    by_percent = math.ceil(cost_tiyin * settings.min_profit_percent / 100)
    return cost_tiyin + max(settings.min_profit_uzs * 100, by_percent)


def effective_markup(
    product: Product, category: Category | None, settings: RuntimeSettings
) -> tuple[float, str]:
    if product.markup_percent is not None:
        return float(product.markup_percent), "product"
    if category is not None and category.markup_percent is not None:
        return float(category.markup_percent), "category"
    return settings.default_markup_percent, "default"


def product_cost(product: Product) -> tuple[Decimal | None, str | None]:
    """The provider (or admin-entered) cost of one unit and its currency."""
    if product.delivery_type is DeliveryType.BITREFILL:
        return dec(product.bitrefill_cost), (product.bitrefill_currency or None)
    return dec(product.cost_amount), (product.cost_currency or None)


@dataclass(frozen=True, slots=True)
class Quote:
    """The engine's answer for one product (also the live preview before saving)."""

    mode: PriceMode
    cost: Decimal | None
    cost_currency: str | None
    rate: Decimal | None
    cost_tiyin: int | None
    markup: float
    markup_source: str
    price_tiyin: int
    min_price_tiyin: int | None
    problem: str | None = None  # no_cost | no_rate

    @property
    def profit_tiyin(self) -> int | None:
        return None if self.cost_tiyin is None else self.price_tiyin - self.cost_tiyin

    @property
    def profit_percent(self) -> float | None:
        if self.cost_tiyin is None or self.cost_tiyin <= 0:
            return None
        return round((self.price_tiyin - self.cost_tiyin) / self.cost_tiyin * 100, 1)

    @property
    def unprofitable(self) -> bool:
        return self.min_price_tiyin is not None and self.price_tiyin < self.min_price_tiyin


def quote(
    product: Product,
    settings: RuntimeSettings,
    rates: Rates,
    *,
    category: Category | None = None,
    mode: PriceMode | None = None,
    markup: float | None = None,
    use_markup_override: bool = False,
    manual_price_tiyin: int | None = None,
    cost: tuple[Decimal | None, str | None] | None = None,
) -> Quote:
    """Price ``product`` under its own settings, or under the given (unsaved) ones."""
    mode = mode or product.price_mode
    amount, currency = cost if cost is not None else product_cost(product)
    rate = rates.rate(currency)
    cost_tiyin = None
    problem = None
    if amount is None or not currency:
        problem = "no_cost"
    elif rate is None:
        problem = "no_rate"
    else:
        cost_tiyin = cost_in_tiyin(amount, currency, rates)

    if use_markup_override:
        if markup is None:  # the product's own markup is being cleared
            if category is not None and category.markup_percent is not None:
                pct, source = float(category.markup_percent), "category"
            else:
                pct, source = settings.default_markup_percent, "default"
        else:
            pct, source = float(markup), "product"
    else:
        pct, source = effective_markup(product, category, settings)

    floor = min_price_tiyin(cost_tiyin, settings) if cost_tiyin is not None else None
    if mode is PriceMode.MARKUP:
        if cost_tiyin is None:
            price = product.price_tiyin  # cannot compute: keep the current price
        else:
            raw = math.ceil(cost_tiyin * (1 + pct / 100))
            price = round_price(max(raw, floor or 0), settings)
    else:
        price = manual_price_tiyin if manual_price_tiyin is not None else product.price_tiyin
    return Quote(
        mode=mode,
        cost=amount,
        cost_currency=currency,
        rate=rate,
        cost_tiyin=cost_tiyin,
        markup=pct,
        markup_source=source,
        price_tiyin=price,
        min_price_tiyin=floor,
        problem=problem,
    )


# --------------------------------------------------------------------------- service


@dataclass(slots=True)
class RepriceReport:
    changed: list[tuple[Product, int, int]] = field(default_factory=list)  # (p, old, new)
    unprofitable: list[Product] = field(default_factory=list)  # newly unprofitable
    recovered: list[Product] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class PriceInput:
    """An admin's pricing change for one product (``None`` keeps a field)."""

    mode: PriceMode | None = None
    markup_percent: float | None = None
    clear_markup: bool = False  # back to the category/default markup
    price_tiyin: int | None = None  # manual mode
    old_price_tiyin: int | None = None
    clear_old_price: bool = False
    cost_amount: str | None = None  # stock/manual products
    cost_currency: str | None = None
    clear_cost: bool = False


@dataclass(slots=True)
class BulkResult:
    applied: int = 0
    blocked: list[int] = field(default_factory=list)  # product ids under the profit floor


class PricingService:
    def __init__(
        self,
        uow: UowFactory,
        runtime: SettingsService,
        *,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._uow = uow
        self._runtime = runtime
        self._clock = clock

    # ------------------------------------------------------------------ rates

    async def rates(self) -> Rates:
        settings = await self._runtime.get()
        buffer = Decimal(str(settings.fx_buffer_percent))
        if settings.fx_mode == "manual":
            values = {k: Decimal(str(v)) for k, v in settings.fx_manual_rates.items()}
            return Rates(values, "manual", buffer)
        async with self._uow() as uow:
            rows = await uow.rates.all()
        values = {r.currency: d for r in rows if (d := dec(r.rate)) is not None}
        newest = max(rows, key=lambda r: r.updated_at, default=None)
        return Rates(
            values,
            "auto",
            buffer,
            updated_at=newest.updated_at if newest else None,
            rate_date=newest.rate_date if newest else None,
        )

    async def store_rates(self, rates: dict[str, tuple[Decimal, str]]) -> int:
        """Save official rates (currency → (so'm per unit, date))."""
        now = self._clock()
        async with self._uow() as uow:
            for code, (rate, date) in rates.items():
                await uow.rates.upsert(code, str(rate), date, now)
            await uow.commit()
        return len(rates)

    # ------------------------------------------------------------------ queries

    async def quotes(self) -> list[tuple[Product, Quote]]:
        settings = await self._runtime.get()
        rates = await self.rates()
        async with self._uow() as uow:
            products = await uow.products.all_for_pricing()
        return [(p, quote(p, settings, rates, category=p.category)) for p in products]

    async def preview(self, product_id: int, change: PriceInput) -> Quote:
        settings = await self._runtime.get()
        rates = await self.rates()
        async with self._uow() as uow:
            product = await uow.products.get(product_id)
        if product is None:
            raise NotFoundError()
        return self._quote_for(product, change, settings, rates)

    def _quote_for(
        self, product: Product, change: PriceInput, settings: RuntimeSettings, rates: Rates
    ) -> Quote:
        cost: tuple[Decimal | None, str | None] | None = None
        if change.clear_cost:
            cost = (None, None)
        elif change.cost_amount is not None and product.delivery_type is not DeliveryType.BITREFILL:
            cost = (dec(change.cost_amount), (change.cost_currency or UZS).upper())
        override = change.clear_markup or change.markup_percent is not None
        return quote(
            product,
            settings,
            rates,
            category=product.category,
            mode=change.mode,
            markup=None if change.clear_markup else change.markup_percent,
            use_markup_override=override,
            manual_price_tiyin=change.price_tiyin,
            cost=cost,
        )

    async def history(self, product_id: int, *, limit: int = 50) -> Sequence[PriceChange]:
        async with self._uow() as uow:
            return await uow.price_changes.for_product(product_id, limit=limit)

    # ------------------------------------------------------------------ changes

    async def apply(self, product_id: int, change: PriceInput, *, admin_id: int) -> Quote:
        """Save an admin's pricing; refuses a price under cost + minimum profit."""
        settings = await self._runtime.get()
        rates = await self.rates()
        async with self._uow() as uow:
            product = await uow.products.get(product_id, for_update=True)
            if product is None:
                raise NotFoundError()
            result = self._apply_one(uow, product, change, settings, rates, admin_id, "admin")
            await uow.commit()
        return result

    def _validate(self, change: PriceInput, product: Product) -> None:
        if change.price_tiyin is not None and change.price_tiyin <= 0:
            raise ValidationError("price_invalid")
        if change.markup_percent is not None and not 0 <= change.markup_percent <= 1000:
            raise ValidationError("markup_invalid")
        if change.cost_amount is not None and not change.clear_cost:
            amount = dec(change.cost_amount)
            if amount is None or amount < 0:
                raise ValidationError("cost_invalid")
            if (change.cost_currency or UZS).upper() not in COST_CURRENCIES:
                raise ValidationError("cost_currency_invalid")
            if product.delivery_type is DeliveryType.BITREFILL:
                raise ValidationError("cost_from_provider")
        if change.old_price_tiyin is not None and change.old_price_tiyin < 0:
            raise ValidationError("price_invalid")

    def _apply_one(
        self,
        uow: UnitOfWork,
        product: Product,
        change: PriceInput,
        settings: RuntimeSettings,
        rates: Rates,
        admin_id: int | None,
        reason: str,
    ) -> Quote:
        self._validate(change, product)
        result = self._quote_for(product, change, settings, rates)
        if result.mode is PriceMode.MARKUP and result.cost_tiyin is None:
            raise ValidationError(f"pricing_{result.problem or 'no_cost'}")
        if result.unprofitable:
            raise ValidationError(
                "price_below_min_profit", min_price=str(result.min_price_tiyin or 0)
            )
        old_price = product.price_tiyin
        if change.clear_cost:
            product.cost_amount = product.cost_currency = None
        elif change.cost_amount is not None:
            product.cost_amount = str(dec(change.cost_amount))
            product.cost_currency = (change.cost_currency or UZS).upper()
        if change.clear_markup:
            product.markup_percent = None
        elif change.markup_percent is not None:
            product.markup_percent = change.markup_percent
        if change.clear_old_price:
            product.old_price_tiyin = None
        elif change.old_price_tiyin is not None:
            product.old_price_tiyin = change.old_price_tiyin or None
        product.price_mode = result.mode
        product.price_tiyin = result.price_tiyin
        product.unprofitable_since = None
        if old_price != result.price_tiyin:
            product.price_updated_at = self._clock()
        self._record(uow, product, result, old_price, reason, admin_id)
        if admin_id is not None:
            uow.audit.record(
                admin_id,
                "pricing.update",
                "product",
                product.id,
                {
                    "mode": result.mode.value,
                    "markup": product.markup_percent,
                    "old": old_price,
                    "new": result.price_tiyin,
                },
            )
        return result

    async def bulk(
        self,
        change: PriceInput,
        *,
        admin_id: int,
        product_ids: Iterable[int] | None = None,
        category_id: int | None = None,
    ) -> BulkResult:
        """The same change for many products; those that would lose money are skipped."""
        settings = await self._runtime.get()
        rates = await self.rates()
        outcome = BulkResult()
        async with self._uow() as uow:
            products = await uow.products.all_for_pricing(for_update=True)
            wanted = set(product_ids) if product_ids is not None else None
            for product in products:
                if wanted is not None and product.id not in wanted:
                    continue
                if category_id is not None and product.category_id != category_id:
                    continue
                try:
                    self._apply_one(uow, product, change, settings, rates, None, "bulk")
                except ValidationError:
                    outcome.blocked.append(product.id)
                else:
                    outcome.applied += 1
            uow.audit.record(
                admin_id,
                "pricing.bulk",
                "product",
                None,
                {
                    "mode": change.mode.value if change.mode else None,
                    "markup": change.markup_percent,
                    "clear_markup": change.clear_markup,
                    "category": category_id,
                    "applied": outcome.applied,
                    "blocked": outcome.blocked,
                },
            )
            await uow.commit()
        return outcome

    async def set_category_markup(
        self, category_id: int, markup: float | None, *, admin_id: int
    ) -> RepriceReport:
        if markup is not None and not 0 <= markup <= 1000:
            raise ValidationError("markup_invalid")
        async with self._uow() as uow:
            category = await uow.categories.get(category_id)
            if category is None:
                raise NotFoundError()
            category.markup_percent = markup
            uow.audit.record(
                admin_id, "pricing.category", "category", category_id, {"markup": markup}
            )
            await uow.commit()
        return await self.reprice_all("category", admin_id=admin_id)

    async def reprice_all(self, reason: str, *, admin_id: int | None = None) -> RepriceReport:
        """Recalculate markup prices and the unprofitable flags after cost or rate moved."""
        settings = await self._runtime.get()
        rates = await self.rates()
        report = RepriceReport()
        now = self._clock()
        async with self._uow() as uow:
            for product in await uow.products.all_for_pricing(for_update=True):
                result = quote(product, settings, rates, category=product.category)
                old = product.price_tiyin
                if product.price_mode is PriceMode.MARKUP and result.price_tiyin != old:
                    product.price_tiyin = result.price_tiyin
                    product.price_updated_at = now
                    self._record(uow, product, result, old, reason, admin_id)
                    report.changed.append((product, old, result.price_tiyin))
                if result.unprofitable and product.unprofitable_since is None:
                    product.unprofitable_since = now
                    report.unprofitable.append(product)
                elif not result.unprofitable and product.unprofitable_since is not None:
                    product.unprofitable_since = None
                    report.recovered.append(product)
            await uow.commit()
        if report.changed or report.unprofitable:
            log.info(
                "pricing.repriced",
                reason=reason,
                changed=len(report.changed),
                unprofitable=len(report.unprofitable),
            )
        return report

    @staticmethod
    def _record(
        uow: UnitOfWork,
        product: Product,
        result: Quote,
        old_price: int | None,
        reason: str,
        admin_id: int | None,
    ) -> None:
        uow.price_changes.add(
            PriceChange(
                product_id=product.id,
                reason=reason,
                admin_id=admin_id,
                cost=str(result.cost) if result.cost is not None else None,
                cost_currency=result.cost_currency,
                rate=str(result.rate) if result.rate is not None else None,
                cost_tiyin=result.cost_tiyin,
                old_price_tiyin=old_price,
                price_tiyin=result.price_tiyin,
                mode=result.mode.value,
                markup_percent=result.markup if result.mode is PriceMode.MARKUP else None,
            )
        )
