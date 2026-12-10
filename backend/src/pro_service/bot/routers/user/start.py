"""/start, deep links, channel check, language choice and registration."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from pro_service.bot.callbacks import Lang, Menu
from pro_service.bot.context import UIFactory
from pro_service.bot.navigation import open_product, send_main_menu
from pro_service.bot.notifier import Notifier
from pro_service.bot.onboarding import (
    PAYLOAD_KEY,
    continue_onboarding,
    membership_checker,
    phone_keyboard,
    pop_payload,
)
from pro_service.bot.states import Registration
from pro_service.bot.ui import UI, show
from pro_service.core.exceptions import AppError
from pro_service.db.models import User
from pro_service.services.accounts import validate_name
from pro_service.services.registry import Services

router = Router(name="start")


async def _finish(
    event: Message | CallbackQuery, user: User, ui: UI, services: Services, state: FSMContext
) -> None:
    """User is fully onboarded: main menu, then honour a pending deep link."""
    payload = await pop_payload(state)
    await state.set_state(None)
    assert event.bot is not None
    chat_id = event.from_user.id if event.from_user else user.id
    await send_main_menu(event.bot, chat_id, ui)
    if payload and payload.startswith("product_") and payload[8:].isdigit():
        await open_product(event.bot, chat_id, ui, services, user, int(payload[8:]))


@router.message(CommandStart())
async def start(
    message: Message,
    command: CommandObject,
    user: User,
    ui: UI,
    services: Services,
    state: FSMContext,
) -> None:
    await state.clear()
    if command.args:
        await state.update_data({PAYLOAD_KEY: command.args})
    if user.is_banned:
        await message.answer(ui.t("errors.banned"))
        return
    if await continue_onboarding(message, user=user, ui=ui, services=services, state=state):
        await _finish(message, user, ui, services, state)


@router.callback_query(Menu.filter(F.to == "chk"))
async def recheck_channels(
    query: CallbackQuery, user: User, ui: UI, services: Services, state: FSMContext
) -> None:
    assert query.bot is not None
    missing = await services.channels.missing(
        user.id, membership_checker(query.bot), use_cache=False
    )
    if missing:
        await query.answer(ui.t("channels.not_joined"), show_alert=True)
        return
    await query.answer()
    if await continue_onboarding(query, user=user, ui=ui, services=services, state=state):
        await _finish(query, user, ui, services, state)


@router.callback_query(Lang.filter())
async def choose_language(
    query: CallbackQuery,
    callback_data: Lang,
    user: User,
    services: Services,
    ui_factory: UIFactory,
    state: FSMContext,
) -> None:
    was_selected = user.language_selected
    user = await services.accounts.set_language(user.id, callback_data.code)
    ui = await ui_factory.for_lang(user.language)
    await query.answer(ui.t("lang.changed"))
    if not user.is_registered:
        await continue_onboarding(query, user=user, ui=ui, services=services, state=state)
        return
    if isinstance(query.message, Message):
        # Keep the picker in history, but retire its buttons.
        await show(query, ui.t("lang.changed"), None)
    assert query.bot is not None
    if was_selected:
        await send_main_menu(query.bot, user.id, ui, text=ui.t("menu.home_hint"))
    else:
        await _finish(query, user, ui, services, state)


@router.message(Registration.name, F.text)
async def registration_name(message: Message, ui: UI, state: FSMContext) -> None:
    try:
        name = validate_name(message.text or "")
    except AppError:
        await message.answer(ui.t("reg.name_invalid"))
        return
    await state.update_data(name=name)
    await state.set_state(Registration.phone)
    await message.answer(ui.t("reg.ask_phone", name=name), reply_markup=phone_keyboard(ui))


@router.message(Registration.name)
async def registration_name_invalid(message: Message, ui: UI) -> None:
    await message.answer(ui.t("reg.name_invalid"))


@router.message(Registration.phone, F.contact)
async def registration_phone(
    message: Message,
    user: User,
    ui: UI,
    services: Services,
    notifier: Notifier,
    state: FSMContext,
) -> None:
    contact = message.contact
    assert contact is not None
    assert message.from_user is not None
    if contact.user_id != message.from_user.id:
        await message.answer(ui.t("reg.phone_foreign"), reply_markup=phone_keyboard(ui))
        return
    data = await state.get_data()
    result = await services.accounts.register(
        user.id, full_name=data.get("name") or user.first_name, phone=contact.phone_number
    )
    await message.answer(ui.t("reg.done"))
    settings = await services.container.runtime.get()
    await notifier.on_registered(result, settings.referral_points_registration)
    await _finish(message, result.user, ui, services, state)


@router.message(Registration.phone)
async def registration_phone_invalid(message: Message, ui: UI) -> None:
    await message.answer(ui.t("reg.use_button"), reply_markup=phone_keyboard(ui))
