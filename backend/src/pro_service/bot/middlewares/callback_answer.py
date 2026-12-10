"""Every callback query gets answered, so no button ever spins forever.

Handlers usually answer themselves (often with a toast or alert). A request middleware on
the bot session records which queries were answered, and the outer middleware answers the
rest silently after the handler finished or the update was filtered out. Failures are
answered by the global error handler (with an alert).
"""

from __future__ import annotations

import contextlib
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from typing import Any

from aiogram import BaseMiddleware, Bot
from aiogram.client.session.middlewares.base import BaseRequestMiddleware, NextRequestMiddlewareType
from aiogram.exceptions import TelegramAPIError
from aiogram.methods import AnswerCallbackQuery, Response, TelegramMethod
from aiogram.methods.base import TelegramType
from aiogram.types import CallbackQuery, TelegramObject

_answered: ContextVar[set[str] | None] = ContextVar("callback_answered", default=None)


class AnswerTracker(BaseRequestMiddleware):
    async def __call__(
        self,
        make_request: NextRequestMiddlewareType[TelegramType],
        bot: Bot,
        method: TelegramMethod[TelegramType],
    ) -> Response[TelegramType]:
        if isinstance(method, AnswerCallbackQuery):
            seen = _answered.get()
            if seen is not None:
                seen.add(method.callback_query_id)
        return await make_request(bot, method)


def install_answer_tracker(bot: Bot) -> None:
    if not any(isinstance(m, AnswerTracker) for m in bot.session.middleware):
        bot.session.middleware(AnswerTracker())


class CallbackAnswerMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        if not isinstance(event, CallbackQuery):
            return await handler(event, data)
        seen: set[str] = set()
        token = _answered.set(seen)
        try:
            result = await handler(event, data)
        finally:
            _answered.reset(token)
        # On exceptions the global error handler answers with an alert instead.
        if event.id not in seen:
            with contextlib.suppress(TelegramAPIError):
                await event.answer()
        return result
