"""Screen dispatcher shared by reply-keyboard taps, inline «Menu» buttons and deep links."""

from __future__ import annotations

import contextlib
from collections.abc import Awaitable, Callable

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from pro_service.bot.callbacks import Menu
from pro_service.bot.screens import account, catalog, community, home
from pro_service.bot.states import FindOrder, Search, SupportChat
from pro_service.bot.ui import UI, kb, send, show
from pro_service.db.models import User
from pro_service.services.registry import Services

Screen = tuple[str, InlineKeyboardMarkup]
Builder = Callable[[UI, User, Services, Bot], Awaitable[Screen]]

SCREEN_KEY = "ps:screen:{}"


async def build_catalog(ui: UI, user: User, s: Services, bot: Bot) -> Screen:
    cats = await s.catalog.categories()
    return catalog.category_list(ui, cats, sum(c.product_count for c in cats))


async def build_history(ui: UI, user: User, s: Services, bot: Bot) -> Screen:
    page = await s.checkout.history(user.id)
    return account.history(ui, page, "all")


async def build_profile(ui: UI, user: User, s: Services, bot: Bot) -> Screen:
    return account.profile(ui, await s.profile.view(user.id))


async def build_subs(ui: UI, user: User, s: Services, bot: Bot) -> Screen:
    return account.subscriptions(ui, await s.subscriptions.active(user.id))


async def build_reviews(ui: UI, user: User, s: Services, bot: Bot) -> Screen:
    services = [svc for svc, _ in await s.catalog.services()]
    return community.review_services(ui, await s.reviews.service_ratings(services))


async def referral_link(bot: Bot, user_id: int) -> str:
    me = await bot.me()
    return f"https://t.me/{me.username}?start=ref_{user_id}"


async def build_contest(ui: UI, user: User, s: Services, bot: Bot) -> Screen:
    view = await s.referral.view(user.id)
    return community.contest(ui, view, await referral_link(bot, user.id))


async def build_rating(ui: UI, user: User, s: Services, bot: Bot) -> Screen:
    return community.rating(ui, await s.referral.view(user.id))


async def build_hub(ui: UI, user: User, s: Services, bot: Bot) -> Screen:
    return home.hub(ui)


async def build_lang(ui: UI, user: User, s: Services, bot: Bot) -> Screen:
    return home.language_picker(ui)


BUILDERS: dict[str, Builder] = {
    "home": build_hub,
    "catalog": build_catalog,
    "history": build_history,
    "profile": build_profile,
    "subs": build_subs,
    "reviews": build_reviews,
    "contest": build_contest,
    "rating": build_rating,
    "lang": build_lang,
}


def prompt_screen(ui: UI, text: str, back: str = "home") -> Screen:
    return text, kb([[ui.btn(ui.t("common.cancel"), Menu(to=back), icon="status.fail")]])


async def open_screen(
    target: str,
    event: Message | CallbackQuery,
    *,
    ui: UI,
    user: User,
    services: Services,
    state: FSMContext,
) -> None:
    """Show ``target``. From a callback it edits in place; from a message it replaces the
    previous navigation screen so the chat never fills up with stale menus."""
    assert event.bot is not None
    await state.set_state(None)
    if target == "search":
        await state.set_state(Search.query)
        screen = prompt_screen(ui, ui.t("catalog.search_prompt"), "catalog")
    elif target == "find":
        await state.set_state(FindOrder.order_id)
        screen = prompt_screen(ui, ui.t("history.find_prompt"), "history")
    elif target == "support":
        await state.set_state(SupportChat.message)
        screen = community.support_prompt(ui)
    else:
        screen = await BUILDERS.get(target, build_hub)(ui, user, services, event.bot)
    await present(event, screen, services=services, user_id=user.id)


async def present(
    event: Message | CallbackQuery, screen: Screen, *, services: Services, user_id: int
) -> Message:
    redis = services.container.redis
    key = SCREEN_KEY.format(user_id)
    if isinstance(event, Message):
        previous = await redis.get(key)
        message = await show(event, *screen)
        if previous and previous.isdigit() and int(previous) != message.message_id:
            assert event.bot is not None
            with contextlib.suppress(TelegramBadRequest):
                await event.bot.delete_message(event.chat.id, int(previous))
    else:
        message = await show(event, *screen)
    await redis.set(key, str(message.message_id), ex=48 * 3600)
    return message


async def send_main_menu(bot: Bot, chat_id: int, ui: UI, *, text: str | None = None) -> None:
    await send(bot, chat_id, text or home.welcome_text(ui), home.main_keyboard(ui))


async def open_product(
    bot: Bot, chat_id: int, ui: UI, services: Services, user: User, product_id: int
) -> None:
    from pro_service.core.exceptions import AppError

    try:
        view = await services.catalog.product(product_id)
    except AppError:
        return
    text, markup = catalog.product_card(ui, view, cat=-2, page=1, auto_renew=False)
    message = await send(bot, chat_id, text, markup)
    await services.container.redis.set(
        SCREEN_KEY.format(user.id), str(message.message_id), ex=48 * 3600
    )
