"""The periodic jobs and their schedule."""

from __future__ import annotations

from datetime import time, timedelta
from typing import TYPE_CHECKING

from pro_service.jobs.backup import run_backup
from pro_service.jobs.scheduler import Job

if TYPE_CHECKING:
    from pro_service.bot.notifier import Notifier
    from pro_service.services.registry import Services


def build_jobs(services: Services, notifier: Notifier) -> list[Job]:
    async def expire_orders() -> int:
        """Unpaid orders past their 15-minute window: release stock, retire pay buttons."""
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

    async def backup() -> str:
        return (await run_backup(services.container.settings)).name

    return [
        Job("expire_orders", expire_orders, every=timedelta(minutes=1)),
        Job("remind_subscriptions", remind_subscriptions, every=timedelta(minutes=15)),
        Job("expire_subscriptions", expire_subscriptions, every=timedelta(minutes=5)),
        Job("backup", backup, daily_at=time(3, 30), lock_seconds=1800),
    ]
