"""Access gate for the main (post-onboarding) router: ban, channels, registration."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message, TelegramObject

from pro_service.bot.onboarding import continue_onboarding, membership_checker
from pro_service.bot.ui import UI
from pro_service.db.models import User
from pro_service.services.registry import Services


class GateMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user: User | None = data.get("user")
        ui: UI | None = data.get("ui")
        services: Services = data["services"]
        if user is None or ui is None or not isinstance(event, Message | CallbackQuery):
            return await handler(event, data)
        if data.get("admin_role") is not None:
            return await handler(event, data)  # admins are never gated
        if user.is_banned:
            if isinstance(event, CallbackQuery):
                await event.answer(ui.t("errors.banned"), show_alert=True)
            else:
                await event.answer(ui.t("errors.banned"))
            return None
        assert event.bot is not None
        missing = await services.channels.missing(user.id, membership_checker(event.bot))
        if missing or not user.language_selected or not user.is_registered:
            state: FSMContext = data["state"]
            if isinstance(event, CallbackQuery):
                await event.answer()
            await continue_onboarding(event, user=user, ui=ui, services=services, state=state)
            return None
        return await handler(event, data)
