"""Pricing, provider sync and HUMO matching runs, with the notifications they cause.

Used by the scheduled jobs (bot process) and by the admin panel's «Refresh now» /
«Sync now» buttons (API process), so both behave the same.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from typing import TYPE_CHECKING

from pro_service.core.logging import get_logger
from pro_service.humo.health import TX_CHANNEL
from pro_service.services.fx import RatesUnavailableError, fetch_cbu_rates
from pro_service.services.pricing import RepriceReport
from pro_service.services.provider_sync import SyncReport

if TYPE_CHECKING:
    from pro_service.bot.notifier import Notifier
    from pro_service.services.registry import Services

log = get_logger(__name__)

FX_LAST = "ps:fx:last"
LISTENER_ALERT = "ps:humo:alerted"


async def notify_pricing(notifier: Notifier, report: RepriceReport | None) -> None:
    if report is None:
        return
    if report.unprofitable:
        await notifier.on_unprofitable(report.unprofitable)


async def notify_sync(notifier: Notifier, report: SyncReport) -> None:
    if report.went_unavailable or report.came_back:
        await notifier.on_availability(report.went_unavailable, report.came_back)
    await notify_pricing(notifier, report.pricing)


async def refresh_rates(services: Services, notifier: Notifier, *, force: bool = False) -> int:
    """Official rates (auto mode), then reprice. Returns the number of currencies stored."""
    runtime = services.container.runtime
    settings = await runtime.get()
    redis = services.container.redis
    if settings.fx_mode != "auto":
        if force:
            await notify_pricing(notifier, await services.pricing.reprice_all("rate"))
        return 0
    last = await redis.get(FX_LAST)
    if isinstance(last, bytes):
        last = last.decode()
    if not force and last and time.time() - float(last) < settings.fx_refresh_hours * 3600:
        return 0
    try:
        rates = await fetch_cbu_rates()
    except RatesUnavailableError:
        if force:
            raise
        return 0
    stored = await services.pricing.store_rates(rates)
    await redis.set(FX_LAST, str(time.time()))
    await notify_pricing(notifier, await services.pricing.reprice_all("rate"))
    return stored


async def sync_provider(services: Services, notifier: Notifier, *, force: bool = False) -> int:
    if not force and not await services.provider_sync.due():
        return 0
    if await services.bitrefill.keys.client() is None:
        return 0
    report = await services.provider_sync.sync()
    await notify_sync(notifier, report)
    return report.checked


async def process_humo(services: Services, notifier: Notifier, tx_id: int) -> None:
    result = await services.humo.process(tx_id)
    if result is not None and not result.matched:
        await notifier.on_unmatched(result.tx)


async def sweep_humo(services: Services, notifier: Notifier) -> int:
    """Transfers the pub/sub message did not reach (restart, network)."""
    ids = await services.humo.pending_ids()
    for tx_id in ids:
        await process_humo(services, notifier, tx_id)
    return len(ids)


async def watch_listener(services: Services, notifier: Notifier) -> int:
    """Tell super admins when automatic payments stop or come back (once per change)."""
    info = await services.humo_accounts.info()
    if not info.connected:
        return 0
    settings = await services.container.runtime.get()
    if settings.payment_mode == "manual":
        return 0
    health = await services.humo_board.read()
    up = health.up()
    redis = services.container.redis
    raw = await redis.get(LISTENER_ALERT)
    previous = raw.decode() if isinstance(raw, bytes) else raw
    state = "up" if up else "down"
    if previous is None:
        await redis.set(LISTENER_ALERT, state)
        return 0
    if previous == state:
        return 0
    if not up and health.state == "connecting":
        return 0  # give a reconnect a moment before alarming anyone
    await redis.set(LISTENER_ALERT, state)
    await notifier.on_listener_state(up, health, fallback=settings.listener_down_fallback)
    return 1


async def consume_humo(services: Services, notifier: Notifier) -> None:
    """Match transfers as soon as the listener announces them (bot process)."""
    redis = services.container.redis
    while True:
        pubsub = redis.pubsub()
        try:
            await pubsub.subscribe(TX_CHANNEL)
            async for message in pubsub.listen():
                if message.get("type") != "message":
                    continue
                try:
                    await process_humo(services, notifier, int(message["data"]))
                except Exception:
                    log.exception("humo.process_failed")
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("humo.consumer_failed")
            await asyncio.sleep(5)
        finally:
            with contextlib.suppress(Exception):
                await pubsub.aclose()
