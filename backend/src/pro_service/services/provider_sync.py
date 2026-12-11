"""Bitrefill catalog sync (ADR-0017): cost, availability and packages of linked products.

For every product linked to Bitrefill, ``GET /products/{id}`` gives the current package
prices (in the Bitrefill account currency, the same currency as the balance) and
``in_stock``. A product whose package disappeared, or that Bitrefill no longer sells,
is taken off sale and admins are told; it comes back by itself when Bitrefill has it
again. Afterwards the pricing engine recalculates markup prices.

``GET /products/{id}`` allows 60 calls a minute, so products are read one per second.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from redis.asyncio import Redis

from pro_service.bitrefill.client import BitrefillError, ProductInfo
from pro_service.bitrefill.keys import BitrefillKeys
from pro_service.core.exceptions import ConflictError
from pro_service.core.logging import get_logger
from pro_service.db.base import utcnow
from pro_service.db.models import Product
from pro_service.db.uow import UowFactory
from pro_service.services.pricing import PricingService, RepriceReport, dec
from pro_service.services.settings import SettingsService

log = get_logger(__name__)

LAST_SYNC = "ps:sync:bitrefill:last"
GONE_CODES = ("not_found", "unavailable_product")
CALL_GAP = 1.05  # seconds between product reads (60/min)


@dataclass(frozen=True, slots=True)
class ProviderState:
    available: bool
    cost: Decimal | None
    error: str | None = None


def link_state(product: Product, info: ProductInfo) -> ProviderState:
    """Cost and availability of the linked package (or amount) in ``info``."""
    if not info.in_stock:
        return ProviderState(False, None, "out_of_stock")
    if product.bitrefill_package_id:
        package = info.package(product.bitrefill_package_id)
        if package is None:
            return ProviderState(False, None, "package_gone")
        return ProviderState(True, package.price)
    value = dec(product.bitrefill_value)
    rng = info.range
    if value is None:
        return ProviderState(False, None, "not_linked")
    if rng is not None and rng.min <= value <= rng.max:
        cost = value * rng.price_rate if rng.price_rate is not None else None
        return ProviderState(True, cost)
    package = next((p for p in info.packages if dec(p.value) == value), None)
    if package is None:
        return ProviderState(False, None, "package_gone")
    return ProviderState(True, package.price)


@dataclass(slots=True)
class SyncReport:
    checked: int = 0
    updated: int = 0
    errors: int = 0
    went_unavailable: list[Product] = field(default_factory=list)
    came_back: list[Product] = field(default_factory=list)
    pricing: RepriceReport | None = None


class ProviderSync:
    def __init__(
        self,
        uow: UowFactory,
        keys: BitrefillKeys,
        pricing: PricingService,
        runtime: SettingsService,
        redis: Redis,
        *,
        account_currency: Callable[[], Awaitable[str | None]],
        clock: Callable[[], datetime] = utcnow,
        gap: float = CALL_GAP,
    ) -> None:
        self._uow = uow
        self._keys = keys
        self._pricing = pricing
        self._runtime = runtime
        self._redis = redis
        self._account_currency = account_currency
        self._clock = clock
        self._gap = gap

    async def due(self) -> bool:
        settings = await self._runtime.get()
        last = await self._redis.get(LAST_SYNC)
        if isinstance(last, bytes):
            last = last.decode()
        if not last:
            return True
        elapsed = self._clock().timestamp() - float(last)
        return elapsed >= settings.bitrefill_sync_minutes * 60

    async def last_sync(self) -> datetime | None:
        last = await self._redis.get(LAST_SYNC)
        return datetime.fromtimestamp(float(last), tz=self._clock().tzinfo) if last else None

    async def sync(self, product_ids: list[int] | None = None) -> SyncReport:
        """Read every linked product from Bitrefill and update cost and availability."""
        client = await self._keys.client()
        if client is None:
            raise ConflictError("bitrefill_no_api_key")
        currency = await self._account_currency()
        async with self._uow() as uow:
            products = [
                p
                for p in await uow.products.bitrefill_linked()
                if product_ids is None or p.id in product_ids
            ]
        report = SyncReport()
        async with client:
            for index, product in enumerate(products):
                if index:
                    await asyncio.sleep(self._gap)
                try:
                    info = await client.product(product.bitrefill_product_id or "")
                    state = link_state(product, info)
                except BitrefillError as exc:
                    if exc.code in GONE_CODES:
                        state = ProviderState(False, None, "not_found")
                        info = None
                    else:  # Bitrefill trouble says nothing about the product: keep it as is
                        report.errors += 1
                        await self._note_error(product.id, exc.code)
                        if exc.code in ("unauthorized", "forbidden"):
                            break
                        continue
                report.checked += 1
                await self._store(product.id, state, info, currency, report)
        if product_ids is None:
            await self._redis.set(LAST_SYNC, str(self._clock().timestamp()))
        report.pricing = await self._pricing.reprice_all("sync")
        log.info(
            "bitrefill.sync",
            checked=report.checked,
            updated=report.updated,
            errors=report.errors,
            unavailable=len(report.went_unavailable),
            back=len(report.came_back),
        )
        return report

    async def _note_error(self, product_id: int, code: str) -> None:
        async with self._uow() as uow:
            product = await uow.products.get(product_id, for_update=True)
            if product is not None:
                product.provider_error = code[:64]
                await uow.commit()

    async def _store(
        self,
        product_id: int,
        state: ProviderState,
        info: ProductInfo | None,
        currency: str | None,
        report: SyncReport,
    ) -> None:
        async with self._uow() as uow:
            product = await uow.products.get(product_id, for_update=True)
            if product is None:
                return
            was = product.provider_available
            product.provider_available = state.available
            product.provider_error = state.error
            product.provider_synced_at = self._clock()
            if info is not None:
                product.bitrefill_packages = [
                    {"id": p.id, "value": p.value, "price": str(p.price) if p.price else None}
                    for p in info.packages[:50]
                ]
            if state.cost is not None:
                new_cost = str(state.cost)
                if new_cost != product.bitrefill_cost:
                    report.updated += 1
                product.bitrefill_cost = new_cost
                if currency:
                    product.bitrefill_currency = currency
            if was and not state.available:
                report.went_unavailable.append(product)
            elif not was and state.available:
                report.came_back.append(product)
            await uow.commit()
