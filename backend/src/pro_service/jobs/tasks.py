"""The periodic jobs and their schedule."""

from __future__ import annotations

from datetime import time, timedelta
from typing import TYPE_CHECKING

from pro_service.jobs import automation
from pro_service.jobs.backup import run_backup
from pro_service.jobs.scheduler import Job

if TYPE_CHECKING:
    from pro_service.bot.notifier import Notifier
    from pro_service.services.registry import Services


def build_jobs(services: Services, notifier: Notifier) -> list[Job]:
    async def expire_orders() -> int:
        """Unpaid (or rejected) orders past their deadline: release stock, retire buttons."""
        expired = await services.checkout.expire_due()
        for order in expired:
            await notifier.on_order_expired(order)
        return len(expired)

    async def remind_subscriptions() -> int:
        """3 days and 1 day before the end (with one-tap renewal)."""
        reminders = await services.subscriptions.due_reminders()
        for reminder in reminders:
            await notifier.on_subscription_reminder(reminder)
        return len(reminders)

    async def expire_subscriptions() -> int:
        ended = await services.subscriptions.expire_lapsed()
        for sub in ended:
            await notifier.on_subscription_ended(sub)
        return len(ended)

    async def remind_receipts() -> int:
        """Receipts nobody has reviewed for the configured number of minutes."""
        receipts = await services.checkout.due_receipt_reminders()
        for receipt in receipts:
            await notifier.on_receipt_reminder(receipt)
        return len(receipts)

    async def poll_bitrefill() -> int:
        """Purchases Bitrefill is still delivering (codes go out as soon as they are ready)."""
        return await services.fulfillment.poll_due()

    async def recover_bitrefill() -> int:
        """A purchase left in «creating» by a crash: never repeated, an admin checks."""
        return await services.fulfillment.recover_stale()

    async def check_bitrefill_balance() -> int:
        low = await services.bitrefill.low_balance()
        if low is None:
            return 0
        settings = await services.container.runtime.get()
        await notifier.on_low_balance(str(low.amount), low.currency, settings.bitrefill_low_balance)
        return 1

    async def refresh_rates() -> int:
        """Central Bank rates every few hours (setting), then prices follow."""
        return await automation.refresh_rates(services, notifier)

    async def sync_bitrefill() -> int:
        """Cost, availability and packages of linked products (interval is a setting)."""
        return await automation.sync_provider(services, notifier)

    async def match_humo() -> int:
        return await automation.sweep_humo(services, notifier)

    async def watch_humo() -> int:
        return await automation.watch_listener(services, notifier)

    async def backup() -> str:
        return (await run_backup(services.container.settings)).name

    return [
        Job("expire_orders", expire_orders, every=timedelta(minutes=1)),
        Job("remind_receipts", remind_receipts, every=timedelta(minutes=1)),
        Job("poll_bitrefill", poll_bitrefill, every=timedelta(seconds=30), lock_seconds=120),
        Job("recover_bitrefill", recover_bitrefill, every=timedelta(minutes=5)),
        Job("check_bitrefill_balance", check_bitrefill_balance, every=timedelta(minutes=30)),
        Job("refresh_rates", refresh_rates, every=timedelta(minutes=15)),
        Job("sync_bitrefill", sync_bitrefill, every=timedelta(minutes=5), lock_seconds=900),
        Job("match_humo", match_humo, every=timedelta(seconds=20)),
        Job("watch_humo", watch_humo, every=timedelta(seconds=30)),
        Job("remind_subscriptions", remind_subscriptions, every=timedelta(minutes=15)),
        Job("expire_subscriptions", expire_subscriptions, every=timedelta(minutes=5)),
        Job("backup", backup, daily_at=time(3, 30), lock_seconds=1800),
    ]
