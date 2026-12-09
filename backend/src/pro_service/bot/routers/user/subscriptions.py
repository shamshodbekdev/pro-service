from __future__ import annotations

from aiogram import Router
from aiogram.types import CallbackQuery

from pro_service.bot.callbacks import Sub
from pro_service.bot.navigation import present
from pro_service.bot.routers.user.orders import render_order
from pro_service.bot.screens import account
from pro_service.bot.ui import UI
from pro_service.db.models import User
from pro_service.services.registry import Services

router = Router(name="subscriptions")


@router.callback_query(Sub.filter())
async def subscription_action(
    query: CallbackQuery, callback_data: Sub, ui: UI, services: Services, user: User
) -> None:
    if callback_data.a == "r":
        await query.answer(ui.t("common.processing"))
        order = await services.subscriptions.renew(callback_data.id, user.id)
        await render_order(query, order, ui=ui, services=services, user=user)
        return
    enabled = callback_data.a == "on"
    await services.subscriptions.set_auto_renew(callback_data.id, user.id, enabled)
    await query.answer(ui.t("subs.autorenew_enabled" if enabled else "subs.autorenew_disabled"))
    screen = account.subscriptions(ui, await services.subscriptions.active(user.id))
    await present(query, screen, services=services, user_id=user.id)
