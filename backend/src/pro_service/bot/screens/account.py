"""History, profile and subscriptions."""

from __future__ import annotations

from aiogram.types import InlineKeyboardMarkup

from pro_service.bot.callbacks import Hist, Menu, Ord, Sub
from pro_service.bot.ui import UI, Rows, kb
from pro_service.core.formatting import ellipsize, progress_bar
from pro_service.db.models import Order
from pro_service.domain.enums import OrderStatus
from pro_service.services.catalog import Page
from pro_service.services.profile import ProfileView
from pro_service.services.subscriptions import SubscriptionView

STATUS_ICON = {
    OrderStatus.AWAITING_PAYMENT: "⏳",
    OrderStatus.PENDING_REVIEW: "🧾",
    OrderStatus.PAID: "💳",
    OrderStatus.DELIVERING: "📦",
    OrderStatus.DELIVERED: "✅",
    OrderStatus.REJECTED: "⚠️",
    OrderStatus.EXPIRED: "⌛️",
    OrderStatus.CANCELLED: "❌",
    OrderStatus.NEEDS_ATTENTION: "📦",
    OrderStatus.REFUNDED: "↩️",
}
FILTERS = ("all", "delivered", "pending", "cancelled")


def history(ui: UI, page: Page[Order], current: str) -> tuple[str, InlineKeyboardMarkup]:
    rows: Rows = [
        [
            ui.btn(("• " if f == current else "") + ui.t(f"history.filter_{f}"), Hist(f=f))
            for f in FILTERS
        ]
    ]
    for order in page.items:
        name = ellipsize(ui.pick(order.product_name), 16)
        amount = ui.amount(order.total_tiyin)
        label = f"{STATUS_ICON[order.status]} {order.public_id} · {name} · {amount}"
        rows.append([ui.btn(label, Ord(id=order.id, a="d"))])
    rows.append(ui.pager(page.page, page.pages, lambda n: Hist(f=current, page=n)))
    rows.append([ui.btn(ui.t("history.find_btn"), Menu(to="find"), icon="nav.search")])
    rows.append([ui.home()])
    text = ui.t("history.title", count=page.total) if page.total else ui.t("history.empty")
    return text, kb(rows)


def profile(ui: UI, view: ProfileView) -> tuple[str, InlineKeyboardMarkup]:
    u = view.user
    lines = [
        ui.t("profile.title"),
        "",
        ui.t("profile.name", value=u.display_name),
        ui.t("profile.username", value=f"@{u.username}" if u.username else "—"),
        ui.t("profile.id", icon=ui.e("misc.id"), value=u.id),
        ui.t("profile.phone", icon=ui.e("misc.phone"), value=u.phone or "—"),
        ui.t("profile.registered", icon=ui.e("misc.calendar"), value=ui.date(u.registered_at)),
        "",
        ui.t("profile.purchases", value=view.purchases),
        ui.t("profile.spent", icon=ui.e("misc.money"), value=ui.money(view.spent_tiyin)),
        ui.t("profile.active", value=view.active_subscriptions),
        ui.t("profile.points", value=u.points),
        ui.t("profile.invited", icon=ui.e("misc.users"), value=view.invited),
    ]
    rows: Rows = [
        [
            ui.btn(ui.t("menu.history"), Menu(to="history"), icon="menu.history"),
            ui.btn(ui.t("history.find_btn"), Menu(to="find"), icon="nav.search"),
        ],
        [ui.btn(ui.t("catalog.mine"), Menu(to="subs"), icon="shop.mine")],
        [ui.home()],
    ]
    return "\n".join(lines), kb(rows)


def subscriptions(ui: UI, views: list[SubscriptionView]) -> tuple[str, InlineKeyboardMarkup]:
    if not views:
        rows: Rows = [
            [ui.btn(ui.t("subs.buy_btn"), Menu(to="catalog"), icon="shop.buy", style="success")],
            [ui.home()],
        ]
        return ui.t("subs.empty"), kb(rows)
    lines = [ui.t("subs.title"), ""]
    rows = []
    for v in views:
        s = v.subscription
        name = f"{ui.pick(s.product.name)} · {ui.duration(s.product.duration_days)}"
        item = ui.t(
            "subs.item",
            icon=ui.emoji.custom_html(s.product.custom_emoji_id, s.product.emoji),
            name=name,
            date=ui.date(s.expires_at),
            days=v.days_left,
            bar=progress_bar(v.progress),
        )
        if s.auto_renew:
            item += f" · {ui.t('subs.autorenew_mark')}"
        lines += [item, ""]
        short = ellipsize(ui.pick(s.product.name), 18)
        rows.append(
            [
                ui.btn(
                    ui.t("subs.renew_btn", name=short),
                    Sub(id=s.id, a="r"),
                    icon="nav.refresh",
                    style="success",
                ),
            ]
        )
        toggle = (
            ui.btn(
                ui.t("subs.autorenew_toggle_off", name=short),
                Sub(id=s.id, a="off"),
                icon="shop.autorenew",
            )
            if s.auto_renew
            else ui.btn(
                ui.t("subs.autorenew_toggle_on", name=short),
                Sub(id=s.id, a="on"),
                icon="shop.autorenew",
            )
        )
        if s.product.auto_renew_available:
            rows.append([toggle])
    rows.append(
        [ui.btn(ui.t("subs.buy_btn"), Menu(to="catalog"), icon="shop.buy", style="success")]
    )
    rows.append([ui.home()])
    return "\n".join(lines).rstrip(), kb(rows)
