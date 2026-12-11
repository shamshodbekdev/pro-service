"""Scheduled jobs: subscription reminders and expiry, order expiry messages."""

from __future__ import annotations

import pytest
from aiogram.methods import EditMessageReplyMarkup, EditMessageText, SendMessage
from sqlalchemy import select

from pro_service.bot.callbacks import Sub
from pro_service.db.models import Product, Subscription
from pro_service.domain.enums import SubscriptionStatus
from pro_service.jobs.tasks import build_jobs
from pro_service.services.checkout import ReceiptFile
from pro_service.services.subscriptions import SubscriptionService

from .conftest import World
from .support import ADMIN_ID
from .test_bot_flows import Harness, harness  # noqa: F401

pytestmark = pytest.mark.integration


async def _paid_subscription(world: World, uid: int = 1, days: int = 30) -> Subscription:
    await world.user(uid)
    product = await world.product(days=days, stock=3)
    order = await world.checkout.create_order(uid, product.id)
    outcome = (await world.pay(order)).outcome
    assert outcome is not None and outcome.subscription is not None
    return outcome.subscription


async def test_reminders_fire_once_at_three_and_one_day(world: World) -> None:
    sub = await _paid_subscription(world)
    subs = SubscriptionService(world.uow, world.checkout, clock=world.clock)
    assert await subs.due_reminders() == []

    world.clock.advance(days=27, hours=1)  # 2 days 23 h left
    due = await subs.due_reminders()
    assert [(r.subscription.id, r.days_left) for r in due] == [(sub.id, 3)]
    assert await subs.due_reminders() == []  # never twice

    world.clock.advance(days=2, hours=1)  # 22 h left
    due = await subs.due_reminders()
    assert [(r.subscription.id, r.days_left) for r in due] == [(sub.id, 1)]
    assert await subs.due_reminders() == []

    assert await subs.expire_lapsed() == []
    world.clock.advance(hours=23)
    ended = await subs.expire_lapsed()
    assert [s.id for s in ended] == [sub.id]
    assert ended[0].status is SubscriptionStatus.EXPIRED
    assert await subs.expire_lapsed() == []


async def test_short_subscription_gets_only_the_last_day_reminder(world: World) -> None:
    await _paid_subscription(world, days=1)
    subs = SubscriptionService(world.uow, world.checkout, clock=world.clock)
    world.clock.advance(hours=1)
    due = await subs.due_reminders()
    assert [r.days_left for r in due] == [1]
    world.clock.advance(hours=1)
    assert await subs.due_reminders() == []  # the 3-day flag was set too


async def test_renewed_subscription_ends_silently(world: World) -> None:
    sub = await _paid_subscription(world)
    subs = SubscriptionService(world.uow, world.checkout, clock=world.clock)
    renewal = await subs.renew(sub.id, 1)
    await world.pay(renewal)

    world.clock.advance(days=29, hours=1)
    assert await subs.due_reminders() == []  # the renewed period starts later
    world.clock.advance(days=1)
    assert await subs.expire_lapsed() == []  # old period ends without a message
    world.clock.advance(days=27)
    assert len(await subs.due_reminders()) == 1  # the new period gets its own reminder


async def test_job_messages(harness: Harness) -> None:  # noqa: F811
    h = harness
    await h.register(7300, "en")
    async with h.services.container.uow() as uow:
        product = (await uow.session.execute(select(Product).limit(1))).scalar_one()
    order = await h.services.checkout.create_order(7300, product.id)

    # An expired order keeps its message; the pay buttons become «Choose again».
    order.bot_message_id = 4242
    await h.notifier.on_order_expired(order)
    edits = [r for r in h.session.requests if isinstance(r, EditMessageReplyMarkup)]
    assert edits and edits[-1].message_id == 4242
    assert edits[-1].reply_markup is not None
    assert edits[-1].reply_markup.inline_keyboard[0][0].callback_data == f"p:{product.id}:0:1"

    await h.services.checkout.submit_receipt(order.id, 7300, ReceiptFile(kind="photo", file_id="f"))
    outcome = (await h.services.checkout.approve(order.id, admin_id=ADMIN_ID)).outcome
    assert outcome is not None
    sub = outcome.subscription
    assert sub is not None
    async with h.services.container.uow() as uow:
        loaded = await uow.subscriptions.get(sub.id)
    assert loaded is not None

    from pro_service.services.subscriptions import Reminder

    start = len(h.session.requests)
    await h.notifier.on_subscription_reminder(Reminder(loaded, 3))
    await h.notifier.on_subscription_ended(loaded)
    sent = [r for r in h.session.requests[start:] if isinstance(r, SendMessage)]
    assert len(sent) == 2
    assert "ends in <b>3 days</b>" in sent[0].text
    assert "has ended" in sent[1].text
    for msg in sent:
        markup = msg.reply_markup
        assert markup is not None
        assert markup.inline_keyboard[0][0].callback_data == f"s:{sub.id}:r"  # one-tap renew

    # «Renew now» under a reminder opens a renewal order in place.
    start = len(h.session.requests)
    await h.click(7300, Sub(id=sub.id, a="r").pack(), lang="en")
    await h.click(7300, Sub(id=sub.id, a="on").pack(), lang="en")
    edits_after = [r for r in h.session.requests[start:] if isinstance(r, EditMessageText)]
    assert any("Order BOT-" in e.text for e in edits_after)
    async with h.services.container.uow() as uow:
        refreshed = await uow.subscriptions.get(sub.id)
        assert refreshed is not None and refreshed.auto_renew

    jobs = {job.name: job for job in build_jobs(h.services, h.notifier)}
    assert set(jobs) == {
        "expire_orders",
        "remind_receipts",
        "refresh_rates",
        "sync_bitrefill",
        "match_humo",
        "watch_humo",
        "poll_bitrefill",
        "recover_bitrefill",
        "check_bitrefill_balance",
        "remind_subscriptions",
        "expire_subscriptions",
        "backup",
    }
    for name in (
        "expire_orders",
        "remind_receipts",
        "poll_bitrefill",
        "recover_bitrefill",
        "check_bitrefill_balance",
        "remind_subscriptions",
        "expire_subscriptions",
    ):
        assert await jobs[name].fn() == 0, name  # nothing due right now (and no key: no call)
