"""Injects services, the current user, admin role and the UI context into handlers."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject
from aiogram.types import User as TgUser

from pro_service.bot.context import UIFactory
from pro_service.bot.notifier import Notifier
from pro_service.services.accounts import TelegramProfile
from pro_service.services.registry import Services

TOUCH_EVERY = 600  # seconds between last_seen updates


class ContextMiddleware(BaseMiddleware):
    def __init__(self, services: Services, notifier: Notifier) -> None:
        self.services = services
        self.notifier = notifier
        self.ui_factory = UIFactory(services)

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        tg_user: TgUser | None = data.get("event_from_user")
        data["services"] = self.services
        data["notifier"] = self.notifier
        if tg_user is None or tg_user.is_bot:
            return await handler(event, data)
        chat = data.get("event_chat")
        if chat is not None and chat.type != "private":
            return None  # the bot works in private chats only

        accounts = self.services.accounts
        user = await accounts.get(tg_user.id)
        redis = self.services.container.redis
        if user is None or await redis.set(f"ps:seen:{tg_user.id}", "1", ex=TOUCH_EVERY, nx=True):
            payload = None
            if user is None and isinstance(event, Message) and event.text:
                parts = event.text.split(maxsplit=1)
                if parts[0].startswith("/start") and len(parts) > 1:
                    payload = parts[1]
            user = await accounts.touch(
                TelegramProfile(
                    id=tg_user.id,
                    first_name=tg_user.first_name,
                    last_name=tg_user.last_name,
                    username=tg_user.username,
                    language_code=tg_user.language_code,
                ),
                start_payload=payload,
            )
        data["user"] = user
        data["admin_role"] = await accounts.admin_role(user.id)
        data["ui"] = await self.ui_factory.for_lang(user.language)
        data["ui_factory"] = self.ui_factory
        return await handler(event, data)


def event_user_id(event: TelegramObject) -> int | None:
    if isinstance(event, Message | CallbackQuery) and event.from_user:
        return event.from_user.id
    return None
