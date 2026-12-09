from __future__ import annotations

from aiogram import Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from pro_service.bot.navigation import send_main_menu
from pro_service.bot.ui import UI

router = Router(name="fallback")


@router.message()
async def unknown_message(message: Message, ui: UI, state: FSMContext) -> None:
    await state.set_state(None)
    assert message.bot is not None
    await send_main_menu(message.bot, message.chat.id, ui, text=ui.t("menu.home_hint"))


@router.callback_query()
async def stale_button(query: CallbackQuery) -> None:
    await query.answer()
