"""First-contact flow: channels → language → name → own phone → main menu."""

from __future__ import annotations

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, KeyboardButton, Message, ReplyKeyboardMarkup

from pro_service.bot.screens import home
from pro_service.bot.states import Registration
from pro_service.bot.ui import UI, send, show
from pro_service.core.logging import get_logger
from pro_service.db.models import User
from pro_service.services.channels import MembershipCheck
from pro_service.services.registry import Services

log = get_logger(__name__)

PAYLOAD_KEY = "start_payload"
MEMBER_STATUSES = {"creator", "administrator", "member", "restricted"}


def membership_checker(bot: Bot) -> MembershipCheck:
    async def check(chat_id: int, user_id: int) -> bool:
        try:
            member = await bot.get_chat_member(chat_id, user_id)
        except (TelegramBadRequest, TelegramForbiddenError) as exc:
            # Misconfigured channel (bot not admin there): don't lock users out.
            log.warning("channel.check_failed", chat_id=chat_id, error=exc.message)
            return True
        if member.status == "restricted":
            return bool(getattr(member, "is_member", False))
        return member.status in MEMBER_STATUSES

    return check


def phone_keyboard(ui: UI) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=ui.t("reg.share_phone"), request_contact=True)]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


async def continue_onboarding(
    event: Message | CallbackQuery,
    *,
    user: User,
    ui: UI,
    services: Services,
    state: FSMContext,
    fresh_check: bool = False,
) -> bool:
    """Show the next onboarding step. Returns ``True`` when the user is fully onboarded."""
    assert event.bot is not None
    missing = await services.channels.missing(
        user.id, membership_checker(event.bot), use_cache=not fresh_check
    )
    if missing:
        await show(event, *home.channel_gate(ui, missing))
        return False
    if not user.language_selected:
        await show(event, *home.language_picker(ui))
        return False
    if not user.is_registered:
        current = await state.get_state()
        if current == Registration.phone.state:
            chat_id = event.chat.id if isinstance(event, Message) else event.from_user.id
            data = await state.get_data()
            await send(
                event.bot,
                chat_id,
                ui.t("reg.ask_phone", name=data.get("name", "")),
                phone_keyboard(ui),
            )
            return False
        await state.set_state(Registration.name)
        await show(event, ui.t("reg.ask_name", icon=ui.e("misc.wave")), None)
        return False
    return True


async def pop_payload(state: FSMContext) -> str | None:
    data = await state.get_data()
    payload = data.get(PAYLOAD_KEY)
    if payload is not None:
        await state.update_data({PAYLOAD_KEY: None})
    return payload if isinstance(payload, str) else None
