"""Broadcast sender.

Admins create broadcasts in the panel (status ``scheduled``). This loop picks them up,
sends them in id order at a safe rate, and stores a resume cursor (``last_user_id``)
after every batch. A restart continues where it stopped, and nobody gets the message twice.
Cancelling in the panel stops it at the next batch.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence

from aiogram import Bot
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramRetryAfter,
)
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy import select

from pro_service.bot.notifier import Notifier
from pro_service.core.logging import get_logger
from pro_service.db.base import utcnow
from pro_service.db.models import Broadcast, User
from pro_service.domain.enums import BroadcastStatus
from pro_service.services.admin import audience_filter
from pro_service.services.registry import Services

log = get_logger(__name__)

BATCH = 100
RATE_PER_SECOND = 20  # below Telegram's ~30 msg/s global limit


def broadcast_markup(buttons: Sequence[dict[str, str]]) -> InlineKeyboardMarkup | None:
    rows = [
        [InlineKeyboardButton(text=b["text"][:64], url=b["url"])]
        for b in buttons
        if b.get("text") and b.get("url")
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None


class Broadcaster:
    def __init__(
        self,
        bot: Bot,
        services: Services,
        notifier: Notifier | None = None,
        *,
        poll_seconds: float = 5.0,
    ) -> None:
        self.bot = bot
        self.services = services
        self.notifier = notifier
        self.poll_seconds = poll_seconds
        self.delay = 1 / RATE_PER_SECOND

    async def run_forever(self) -> None:
        while True:
            try:
                while await self.run_once():
                    pass
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("broadcast.loop_failed")
            await asyncio.sleep(self.poll_seconds)

    async def run_once(self) -> bool:
        """Send the next due broadcast to completion. Returns False when none is due."""
        uow_factory = self.services.container.uow
        async with uow_factory() as uow:
            item = (
                await uow.session.execute(
                    select(Broadcast)
                    .where(
                        Broadcast.status.in_((BroadcastStatus.SCHEDULED, BroadcastStatus.RUNNING)),
                        (Broadcast.scheduled_at.is_(None)) | (Broadcast.scheduled_at <= utcnow()),
                    )
                    .order_by(Broadcast.id)
                    .limit(1)
                    .with_for_update(skip_locked=True)
                )
            ).scalar_one_or_none()
            if item is None:
                return False
            if item.status is BroadcastStatus.SCHEDULED:
                item.status = BroadcastStatus.RUNNING
                item.started_at = utcnow()
            await uow.commit()
            broadcast_id = item.id
        log.info("broadcast.started", broadcast_id=broadcast_id)
        await self._send_all(broadcast_id)
        return True

    async def _send_all(self, broadcast_id: int) -> None:
        uow_factory = self.services.container.uow
        while True:
            async with uow_factory() as uow:
                item = await uow.session.get(Broadcast, broadcast_id)
                assert item is not None
                if item.status is not BroadcastStatus.RUNNING:
                    log.info("broadcast.stopped", broadcast_id=broadcast_id, status=item.status)
                    return
                cursor = item.last_user_id or 0
                recipients = list(
                    (
                        await uow.session.execute(
                            select(User.id)
                            .where(
                                User.id > cursor,
                                *audience_filter(item.audience, item.audience_language),
                            )
                            .order_by(User.id)
                            .limit(BATCH)
                        )
                    )
                    .scalars()
                    .all()
                )
                text, markup = item.text, broadcast_markup(item.buttons)
            if not recipients:
                await self._finish(broadcast_id)
                return
            sent = blocked = failed = 0
            for user_id in recipients:
                outcome = await self._send_one(user_id, text, markup)
                if outcome == "sent":
                    sent += 1
                elif outcome == "blocked":
                    blocked += 1
                    await self.services.accounts.mark_blocked(user_id)
                else:
                    failed += 1
                await asyncio.sleep(self.delay)
            async with uow_factory() as uow:
                item = await uow.session.get(Broadcast, broadcast_id, with_for_update=True)
                assert item is not None
                item.sent += sent
                item.blocked += blocked
                item.failed += failed
                item.last_user_id = recipients[-1]
                await uow.commit()

    async def _send_one(self, user_id: int, text: str, markup: InlineKeyboardMarkup | None) -> str:
        for _ in range(3):
            try:
                await self.bot.send_message(user_id, text, reply_markup=markup)
                return "sent"
            except TelegramRetryAfter as exc:
                await asyncio.sleep(exc.retry_after + 1)
            except TelegramForbiddenError:
                return "blocked"
            except TelegramBadRequest as exc:
                if "chat not found" in exc.message.lower():
                    return "blocked"
                log.warning("broadcast.bad_request", user_id=user_id, error=exc.message)
                return "failed"
            except Exception:
                log.exception("broadcast.send_failed", user_id=user_id)
                return "failed"
        return "failed"

    async def _finish(self, broadcast_id: int) -> None:
        async with self.services.container.uow() as uow:
            item = await uow.session.get(Broadcast, broadcast_id, with_for_update=True)
            assert item is not None
            if item.status is BroadcastStatus.RUNNING:
                item.status = BroadcastStatus.DONE
                item.finished_at = utcnow()
            await uow.commit()
            creator, stats = item.created_by, (item.sent, item.blocked, item.failed)
        log.info("broadcast.done", broadcast_id=broadcast_id, sent=stats[0])
        if self.notifier is not None:
            await self.notifier.to_user(
                creator,
                lambda ui: (
                    ui.t(
                        "admin.broadcast_done",
                        id=broadcast_id,
                        sent=stats[0],
                        blocked=stats[1],
                        failed=stats[2],
                    ),
                    None,
                ),
            )
