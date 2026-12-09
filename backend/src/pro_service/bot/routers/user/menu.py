"""Main menu: reply-keyboard taps and inline «Menu» callbacks."""

from __future__ import annotations

from typing import Any

from aiogram import F, Router
from aiogram.filters import BaseFilter, Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from pro_service.bot.callbacks import Menu
from pro_service.bot.context import UIFactory
from pro_service.bot.navigation import open_screen, send_main_menu
from pro_service.bot.screens.home import menu_lookup
from pro_service.bot.ui import UI
from pro_service.db.models import User
from pro_service.domain.enums import Language
from pro_service.services.registry import Services

router = Router(name="menu")


class MenuText(BaseFilter):
    """Matches reply-keyboard labels in any language (with or without emoji)."""

    async def __call__(self, message: Message, ui_factory: UIFactory) -> bool | dict[str, Any]:
        if not message.text:
            return False
        uis = [await ui_factory.for_lang(lang.value) for lang in Language]
        target = menu_lookup(uis).get(message.text.strip())
        return {"target": target} if target else False


@router.message(Command("menu", "help"))
async def menu_command(message: Message, ui: UI, state: FSMContext) -> None:
    await state.set_state(None)
    assert message.bot is not None
    await send_main_menu(message.bot, message.chat.id, ui)


@router.message(MenuText())
async def menu_tap(
    message: Message, target: str, ui: UI, user: User, services: Services, state: FSMContext
) -> None:
    await open_screen(target, message, ui=ui, user=user, services=services, state=state)


@router.callback_query(Menu.filter(F.to != "chk"))
async def menu_callback(
    query: CallbackQuery,
    callback_data: Menu,
    ui: UI,
    user: User,
    services: Services,
    state: FSMContext,
) -> None:
    await query.answer()
    await open_screen(callback_data.to, query, ui=ui, user=user, services=services, state=state)


@router.callback_query(F.data == "noop")
async def noop(query: CallbackQuery) -> None:
    await query.answer()
