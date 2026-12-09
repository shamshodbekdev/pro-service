"""Admin side of support tickets and review moderation inside the bot."""

from __future__ import annotations

from typing import Any

from aiogram import F, Router
from aiogram.filters import BaseFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message, TelegramObject

from pro_service.bot.callbacks import ReviewMod, Ticket
from pro_service.bot.notifier import Notifier
from pro_service.bot.states import AdminReply
from pro_service.bot.ui import UI
from pro_service.db.models import User
from pro_service.domain.enums import AdminRole, MediaType
from pro_service.services.registry import Services

router = Router(name="admin-support")


class IsAdmin(BaseFilter):
    def __init__(self, minimum: AdminRole = AdminRole.SUPPORT) -> None:
        self.minimum = minimum

    async def __call__(
        self, event: TelegramObject, admin_role: AdminRole | None = None
    ) -> bool | dict[str, Any]:
        return admin_role is not None and admin_role.rank >= self.minimum.rank


@router.callback_query(Ticket.filter(F.a == "r"), IsAdmin())
async def ask_reply(query: CallbackQuery, callback_data: Ticket, ui: UI, state: FSMContext) -> None:
    await query.answer()
    await state.set_state(AdminReply.text)
    await state.update_data(ticket_id=callback_data.id)
    assert query.bot is not None
    await query.bot.send_message(
        query.from_user.id, ui.t("admin.ticket_reply_prompt", ticket=callback_data.id)
    )


@router.message(AdminReply.text, F.text | F.photo, IsAdmin())
async def send_reply(
    message: Message, ui: UI, user: User, services: Services, notifier: Notifier, state: FSMContext
) -> None:
    data = await state.get_data()
    ticket_id = int(data["ticket_id"])
    photo = message.photo[-1].file_id if message.photo else None
    post = await services.support.admin_reply(
        ticket_id,
        user.id,
        message.text or message.caption,
        media_type=MediaType.PHOTO if photo else MediaType.NONE,
        media_file_id=photo,
    )
    await state.set_state(None)
    delivered = await notifier.on_ticket_reply(post)
    text = ui.t("admin.ticket_replied", ticket=ticket_id)
    if not delivered:
        text += "\n" + ui.t("admin.user_blocked_bot")
    await message.answer(text)


@router.callback_query(Ticket.filter(F.a == "c"), IsAdmin())
async def close_ticket(
    query: CallbackQuery,
    callback_data: Ticket,
    ui: UI,
    user: User,
    services: Services,
    notifier: Notifier,
) -> None:
    ticket = await services.support.close(callback_data.id, by_admin=user.id)
    await query.answer(ui.t("admin.ticket_closed", ticket=ticket.id))
    if isinstance(query.message, Message):
        await query.message.edit_reply_markup(reply_markup=None)
    await notifier.on_ticket_closed(ticket.id, ticket.user_id)


@router.callback_query(ReviewMod.filter(), IsAdmin(AdminRole.ADMIN))
async def moderate(
    query: CallbackQuery, callback_data: ReviewMod, ui: UI, user: User, services: Services
) -> None:
    review = await services.reviews.moderate(
        callback_data.id, approve=bool(callback_data.ok), admin_id=user.id
    )
    await query.answer(ui.t("admin.review_done", status=review.status.value))
    if isinstance(query.message, Message):
        await query.message.edit_reply_markup(reply_markup=None)
