"""``/admin``: a short live summary with a button into the admin Mini App."""

from __future__ import annotations

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import InlineKeyboardButton, Message

from pro_service.bot.routers.admin.support import IsAdmin
from pro_service.bot.ui import UI, kb, send
from pro_service.domain.enums import AdminRole
from pro_service.services.admin import Dashboard
from pro_service.services.registry import Services

router = Router(name="admin-panel")


def panel_text(ui: UI, d: Dashboard) -> str:
    return ui.t(
        "admin.panel",
        revenue_today=ui.money(d.revenue_today),
        orders_today=d.orders_today,
        revenue_month=ui.money(d.revenue_month),
        orders_month=d.orders_month,
        users_total=d.users_total,
        users_today=d.users_today,
        pending=d.pending_orders,
        manual=d.manual_delivery,
        tickets=d.open_tickets,
        reviews=d.pending_reviews,
        review=d.pending_review,
        attention=d.needs_attention,
    )


@router.message(Command("admin"), IsAdmin(AdminRole.SUPPORT))
async def admin_panel(message: Message, ui: UI, services: Services) -> None:
    d = await services.admin.dashboard(days=1)
    rows: list[list[InlineKeyboardButton]] = []
    if ui.miniapp:
        rows.append(
            [ui.btn(ui.t("admin.open_panel"), web_app=ui.webapp_url("/admin"), style="primary")]
        )
        shortcuts = []
        if d.pending_review:
            shortcuts.append(
                ui.btn(
                    ui.t("admin.open_payments", count=d.pending_review),
                    web_app=ui.webapp_url("/admin/payments"),
                    style="success",
                )
            )
        if d.manual_delivery or d.needs_attention:
            shortcuts.append(
                ui.btn(ui.t("admin.open_orders"), web_app=ui.webapp_url("/admin/orders"))
            )
        if d.open_tickets:
            shortcuts.append(
                ui.btn(ui.t("admin.open_tickets"), web_app=ui.webapp_url("/admin/tickets"))
            )
        if shortcuts:
            rows.append(shortcuts)
    assert message.bot is not None
    await send(message.bot, message.chat.id, panel_text(ui, d), kb(rows) if rows else None)
