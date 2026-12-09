"""Per-user rate limiting in Redis (fixed 1-second window)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject
from redis.asyncio import Redis


class ThrottlingMiddleware(BaseMiddleware):
    def __init__(self, redis: Redis, *, limit: int = 5, window: int = 1) -> None:
        self.redis = redis
        self.limit = limit
        self.window = window

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user = data.get("event_from_user")
        if user is None:
            return await handler(event, data)
        key = f"ps:thr:{user.id}"
        count = await self.redis.incr(key)
        if count == 1:
            await self.redis.expire(key, self.window)
        if count > self.limit:
            if isinstance(event, CallbackQuery):
                ui = data.get("ui")
                text = ui.t("errors.rate_limited") if ui else "⏳"
                await event.answer(text, show_alert=False)
            elif isinstance(event, Message) and count == self.limit + 1:
                ui = data.get("ui")
                if ui:
                    await event.answer(ui.t("errors.rate_limited"))
            return None
        return await handler(event, data)
