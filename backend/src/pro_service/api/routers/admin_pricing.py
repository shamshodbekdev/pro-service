"""Admin API: pricing engine, exchange rates and Bitrefill sync (ADR-0017).

Product prices and markups: ``admin``. Global pricing rules and rates: ``super_admin``
(they are part of ``/settings``); refreshing rates and syncing costs: ``admin``.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from pro_service.api.deps import AdminDep, NotifierDep, ServicesDep, SuperAdminDep, rate_limit
from pro_service.api.schemas import Model
from pro_service.core.exceptions import ConflictError
from pro_service.core.logging import get_logger
from pro_service.db.models import PriceChange, Product
from pro_service.domain.enums import PriceMode
from pro_service.jobs import automation
from pro_service.services.fx import RatesUnavailableError
from pro_service.services.pricing import PriceInput, Quote

router = APIRouter(prefix="/v1/admin/pricing", tags=["admin-pricing"])
log = get_logger(__name__)

SYNC_LOCK = "ps:sync:bitrefill:running"
_background: set[asyncio.Task[Any]] = set()


def _num(value: Decimal | None) -> str | None:
    return None if value is None else format(value.normalize(), "f")


class QuoteOut(Model):
    mode: PriceMode
    cost: str | None
    cost_currency: str | None
    rate: str | None
    cost_tiyin: int | None
    markup: float
    markup_source: str
    price: int
    min_price: int | None
    profit: int | None
    profit_percent: float | None
    unprofitable: bool
    problem: str | None


def quote_out(q: Quote) -> QuoteOut:
    return QuoteOut(
        mode=q.mode,
        cost=_num(q.cost),
        cost_currency=q.cost_currency,
        rate=_num(q.rate),
        cost_tiyin=q.cost_tiyin,
        markup=q.markup,
        markup_source=q.markup_source,
        price=q.price_tiyin,
        min_price=q.min_price_tiyin,
        profit=q.profit_tiyin,
        profit_percent=q.profit_percent,
        unprofitable=q.unprofitable,
        problem=q.problem,
    )


class PricingRow(Model):
    id: int
    name: dict[str, str]
    service: str
    category_id: int
    category: dict[str, str]
    delivery_type: str
    is_active: bool
    product_markup: float | None
    old_price: int | None
    available: bool
    provider_error: str | None
    synced_at: datetime | None
    price_updated_at: datetime | None
    unprofitable_since: datetime | None
    bitrefill_name: str | None
    quote: QuoteOut


def row_out(p: Product, q: Quote) -> PricingRow:
    return PricingRow(
        id=p.id,
        name=dict(p.name),
        service=p.service,
        category_id=p.category_id,
        category=dict(p.category.name) if p.category else {},
        delivery_type=p.delivery_type.value,
        is_active=p.is_active,
        product_markup=p.markup_percent,
        old_price=p.old_price_tiyin,
        available=p.provider_available,
        provider_error=p.provider_error,
        synced_at=p.provider_synced_at,
        price_updated_at=p.price_updated_at,
        unprofitable_since=p.unprofitable_since,
        bitrefill_name=p.bitrefill_name,
        quote=quote_out(q),
    )


class RatesOut(Model):
    source: str
    buffer_percent: float
    rates: dict[str, str]
    manual_rates: dict[str, float]
    rate_date: str | None
    updated_at: datetime | None
    refresh_hours: int


class CategoryMarkupOut(Model):
    id: int
    name: dict[str, str]
    markup_percent: float | None


class PricingOut(Model):
    rows: list[PricingRow]
    rates: RatesOut
    categories: list[CategoryMarkupOut]
    default_markup: float
    last_sync: datetime | None
    sync_running: bool


class PriceIn(BaseModel):
    mode: PriceMode | None = None
    markup_percent: float | None = Field(default=None, ge=0, le=1000)
    clear_markup: bool = False
    price: int | None = Field(default=None, gt=0, le=10**12)  # tiyin
    old_price: int | None = Field(default=None, ge=0, le=10**12)
    clear_old_price: bool = False
    cost: str | None = Field(default=None, max_length=24)
    cost_currency: Literal["USD", "UZS"] | None = None
    clear_cost: bool = False

    def to_input(self) -> PriceInput:
        return PriceInput(
            mode=self.mode,
            markup_percent=self.markup_percent,
            clear_markup=self.clear_markup,
            price_tiyin=self.price,
            old_price_tiyin=self.old_price,
            clear_old_price=self.clear_old_price,
            cost_amount=self.cost,
            cost_currency=self.cost_currency,
            clear_cost=self.clear_cost,
        )


class BulkIn(PriceIn):
    scope: Literal["selected", "category", "all"]
    product_ids: list[int] = Field(default_factory=list, max_length=1000)
    category_id: int | None = None


class BulkOut(Model):
    applied: int
    blocked: list[int]


class CategoryMarkupIn(BaseModel):
    markup_percent: float | None = Field(default=None, ge=0, le=1000)


class HistoryOut(Model):
    id: int
    reason: str
    admin_id: int | None
    cost: str | None
    cost_currency: str | None
    rate: str | None
    cost_tiyin: int | None
    old_price: int | None
    price: int
    mode: str
    markup_percent: float | None
    created_at: datetime


def history_out(h: PriceChange) -> HistoryOut:
    return HistoryOut(
        id=h.id,
        reason=h.reason,
        admin_id=h.admin_id,
        cost=h.cost,
        cost_currency=h.cost_currency,
        rate=h.rate,
        cost_tiyin=h.cost_tiyin,
        old_price=h.old_price_tiyin,
        price=h.price_tiyin,
        mode=h.mode,
        markup_percent=h.markup_percent,
        created_at=h.created_at,
    )


class SyncOut(Model):
    started: bool
    running: bool


async def _rates_out(services: Any) -> RatesOut:
    settings = await services.container.runtime.get()
    rates = await services.pricing.rates()
    return RatesOut(
        source=rates.source,
        buffer_percent=settings.fx_buffer_percent,
        rates={k: _num(v) or "" for k, v in sorted(rates.values.items())},
        manual_rates=settings.fx_manual_rates,
        rate_date=rates.rate_date,
        updated_at=rates.updated_at,
        refresh_hours=settings.fx_refresh_hours,
    )


@router.get("", response_model=PricingOut)
async def pricing(principal: AdminDep, services: ServicesDep) -> PricingOut:
    settings = await services.container.runtime.get()
    rows = [row_out(p, q) for p, q in await services.pricing.quotes()]
    async with services.container.uow() as uow:
        categories = await uow.categories.list(active_only=False)
    return PricingOut(
        rows=rows,
        rates=await _rates_out(services),
        categories=[
            CategoryMarkupOut(id=c.id, name=dict(c.name), markup_percent=c.markup_percent)
            for c in categories
        ],
        default_markup=settings.default_markup_percent,
        last_sync=await services.provider_sync.last_sync(),
        sync_running=bool(await services.container.redis.exists(SYNC_LOCK)),
    )


@router.post("/{product_id}/preview", response_model=QuoteOut)
async def preview(
    product_id: int, body: PriceIn, principal: AdminDep, services: ServicesDep
) -> QuoteOut:
    """What the price would be, before saving (live preview in the panel)."""
    return quote_out(await services.pricing.preview(product_id, body.to_input()))


@router.put("/{product_id}", response_model=QuoteOut)
async def save_price(
    product_id: int, body: PriceIn, principal: AdminDep, services: ServicesDep
) -> QuoteOut:
    return quote_out(
        await services.pricing.apply(product_id, body.to_input(), admin_id=principal.id)
    )


@router.post("/bulk", response_model=BulkOut)
async def bulk(body: BulkIn, principal: AdminDep, services: ServicesDep) -> BulkOut:
    ids = body.product_ids if body.scope == "selected" else None
    category = body.category_id if body.scope == "category" else None
    if body.scope == "category" and category is None:
        raise ConflictError("category_required")
    result = await services.pricing.bulk(
        body.to_input(), admin_id=principal.id, product_ids=ids, category_id=category
    )
    return BulkOut(applied=result.applied, blocked=result.blocked)


@router.put("/categories/{category_id}", response_model=BulkOut)
async def category_markup(
    category_id: int,
    body: CategoryMarkupIn,
    principal: AdminDep,
    services: ServicesDep,
    notifier: NotifierDep,
) -> BulkOut:
    report = await services.pricing.set_category_markup(
        category_id, body.markup_percent, admin_id=principal.id
    )
    await automation.notify_pricing(notifier, report)
    return BulkOut(applied=len(report.changed), blocked=[p.id for p in report.unprofitable])


@router.get("/{product_id}/history", response_model=list[HistoryOut])
async def history(product_id: int, principal: AdminDep, services: ServicesDep) -> list[HistoryOut]:
    return [history_out(h) for h in await services.pricing.history(product_id)]


@router.get("/rates", response_model=RatesOut)
async def rates(principal: AdminDep, services: ServicesDep) -> RatesOut:
    return await _rates_out(services)


@router.post("/rates/refresh", response_model=RatesOut)
async def refresh_rates(
    principal: AdminDep, services: ServicesDep, notifier: NotifierDep
) -> RatesOut:
    await rate_limit(services, "fx-refresh", limit=6, window=600)
    try:
        await automation.refresh_rates(services, notifier, force=True)
    except RatesUnavailableError as exc:
        raise ConflictError("rates_unavailable") from exc
    return await _rates_out(services)


@router.post("/sync", response_model=SyncOut, status_code=202)
async def sync_now(principal: AdminDep, services: ServicesDep, notifier: NotifierDep) -> SyncOut:
    """Start a Bitrefill cost/availability sync in the background (one at a time)."""
    redis = services.container.redis
    if await services.bitrefill.keys.client() is None:
        raise ConflictError("bitrefill_no_api_key")
    if not await redis.set(SYNC_LOCK, str(principal.id), ex=900, nx=True):
        return SyncOut(started=False, running=True)
    await rate_limit(services, "bitrefill-sync", limit=10, window=3600)

    async def run() -> None:
        try:
            await automation.sync_provider(services, notifier, force=True)
        except Exception:
            log.exception("pricing.sync_failed")
        finally:
            await redis.delete(SYNC_LOCK)

    task = asyncio.create_task(run())
    _background.add(task)
    task.add_done_callback(_background.discard)
    return SyncOut(started=True, running=True)


async def start_product_sync(services: Any, notifier: Any, product_id: int) -> None:
    """Sync one freshly linked product in the background (needs a Bitrefill key)."""
    if await services.bitrefill.keys.client() is None:
        return

    async def run() -> None:
        try:
            report = await services.provider_sync.sync([product_id])
            await automation.notify_sync(notifier, report)
        except Exception:
            log.exception("pricing.product_sync_failed", product_id=product_id)

    task = asyncio.create_task(run())
    _background.add(task)
    task.add_done_callback(_background.discard)


@router.post("/reprice", response_model=BulkOut)
async def reprice(
    principal: SuperAdminDep, services: ServicesDep, notifier: NotifierDep
) -> BulkOut:
    """Recalculate every markup price now (after changing rules)."""
    report = await services.pricing.reprice_all("admin", admin_id=principal.id)
    await automation.notify_pricing(notifier, report)
    return BulkOut(applied=len(report.changed), blocked=[p.id for p in report.unprofitable])
