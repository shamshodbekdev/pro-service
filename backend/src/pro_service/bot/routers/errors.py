"""Global error handling: friendly message to the user, log + rate-limited admin alert."""

from __future__ import annotations

from aiogram import Router
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import CallbackQuery, ErrorEvent, Message

from pro_service.bot.context import UIFactory
from pro_service.bot.notifier import Notifier
from pro_service.core.exceptions import AppError
from pro_service.core.logging import get_logger
from pro_service.services.registry import Services

log = get_logger(__name__)
router = Router(name="errors")


@router.errors()
async def on_error(event: ErrorEvent, services: Services, notifier: Notifier) -> bool:
    update = event.update
    target: Message | CallbackQuery | None = update.message or update.callback_query
    user = target.from_user if target else None
    ui = await UIFactory(services).for_user(user.id) if user else None
    exc = event.exception

    if isinstance(exc, TelegramForbiddenError) and user:
        await services.accounts.mark_blocked(user.id)
        return True

    if isinstance(exc, AppError):
        log.info("bot.app_error", code=exc.code, user_id=user.id if user else None)
        text = ui.t(f"errors.{exc.code}", **exc.params) if ui else exc.code
    else:
        log.error(
            "bot.unhandled_error",
            exc_info=exc,
            update_id=update.update_id,
            user_id=user.id if user else None,
        )
        await notifier.on_error(exc, f"update {update.update_id} user {user.id if user else '-'}")
        text = ui.t("errors.unexpected") if ui else "Error"

    try:
        if isinstance(target, CallbackQuery):
            await target.answer(text[:200], show_alert=True)
        elif isinstance(target, Message):
            await target.answer(text)
    except TelegramBadRequest:
        pass
    return True
