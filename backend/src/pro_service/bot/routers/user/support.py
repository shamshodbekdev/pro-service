from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from pro_service.bot.callbacks import Ticket
from pro_service.bot.navigation import present
from pro_service.bot.notifier import Notifier
from pro_service.bot.screens import community
from pro_service.bot.states import SupportChat
from pro_service.bot.ui import UI, kb
from pro_service.db.models import User
from pro_service.domain.enums import MediaType
from pro_service.services.registry import Services

router = Router(name="support")


@router.callback_query(Ticket.filter(F.a == "u"))
async def reply_to_admin(
    query: CallbackQuery, ui: UI, services: Services, user: User, state: FSMContext
) -> None:
    await query.answer()
    await state.set_state(SupportChat.message)
    await present(query, community.support_prompt(ui), services=services, user_id=user.id)


@router.message(SupportChat.message, F.text | F.photo)
async def user_message(
    message: Message, ui: UI, services: Services, user: User, notifier: Notifier, state: FSMContext
) -> None:
    photo = message.photo[-1].file_id if message.photo else None
    post = await services.support.user_message(
        user.id,
        message.text or message.caption,
        media_type=MediaType.PHOTO if photo else MediaType.NONE,
        media_file_id=photo,
    )
    await state.set_state(None)
    await message.answer(
        ui.t("support.sent", ticket=post.ticket.id), reply_markup=kb([[ui.home()]])
    )
    await notifier.on_ticket(post)


@router.message(SupportChat.message)
async def unsupported(message: Message, ui: UI) -> None:
    await message.answer(ui.t("support.unsupported"))
