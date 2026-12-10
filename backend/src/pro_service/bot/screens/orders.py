"""Order, payment and delivery screens."""

from __future__ import annotations

from aiogram.types import InlineKeyboardMarkup

from pro_service.bot.callbacks import Hist, Menu, Ord, Pay, Prod, Rev
from pro_service.bot.ui import UI, Rows, kb
from pro_service.db.models import Order, Payment, PromoCode, Subscription
from pro_service.delivery.base import Delivery
from pro_service.domain.enums import OrderStatus, PaymentMethod

METHOD_NAMES = {PaymentMethod.PAYME: "Payme", PaymentMethod.CLICK: "Click"}
METHOD_ICONS = {PaymentMethod.PAYME: "pay.payme", PaymentMethod.CLICK: "pay.click"}


def order_name(ui: UI, order: Order) -> str:
    return f"{ui.pick(order.product_name)} · {ui.duration(order.product.duration_days)}"


def order_lines(ui: UI, order: Order, promo: PromoCode | None = None) -> list[str]:
    lines = [
        ui.t("order.title", order_id=order.public_id),
        "",
        ui.t("order.product", name=order_name(ui, order)),
    ]
    if order.discount_tiyin:
        lines.append(ui.t("order.price", price=ui.money(order.price_tiyin)))
        lines.append(
            ui.t(
                "order.discount",
                code=promo.code if promo else "promo",
                amount=ui.money(order.discount_tiyin),
            )
        )
    lines.append(ui.t("order.total", total=ui.money(order.total_tiyin)))
    if order.renewal_of_id:
        lines.append(ui.t("order.renewal"))
    elif order.auto_renew:
        lines.append(ui.t("order.autorenew"))
    return lines


def pending_order(
    ui: UI, order: Order, methods: list[PaymentMethod], promo: PromoCode | None = None
) -> tuple[str, InlineKeyboardMarkup]:
    lines = order_lines(ui, order, promo)
    minutes = ui.runtime.order_expiry_minutes
    lines += [
        "",
        ui.t("order.choose_method"),
        "",
        ui.t(
            "order.valid_for",
            icon=ui.e("pay.timer"),
            minutes=minutes,
            until=ui.time(order.expires_at),
        ),
    ]
    action = {PaymentMethod.PAYME: "pm", PaymentMethod.CLICK: "cl"}
    rows: Rows = [
        [
            ui.btn(
                METHOD_NAMES[m],
                Ord(id=order.id, a=action[m]),
                icon=METHOD_ICONS[m],
                style="success",
            )
            for m in methods
        ]
    ]
    if order.discount_tiyin:
        rows.append(
            [ui.btn(ui.t("order.promo_remove"), Ord(id=order.id, a="px"), icon="shop.promo")]
        )
    else:
        rows.append([ui.btn(ui.t("order.promo_btn"), Ord(id=order.id, a="pr"), icon="shop.promo")])
    rows.append(
        [
            ui.btn(
                ui.t("order.cancel_btn"),
                Ord(id=order.id, a="x"),
                icon="status.fail",
                style="danger",
            )
        ]
    )
    rows.append([ui.back(Prod(id=order.product_id, cat=-2)), ui.home()])
    return "\n".join(lines), kb(rows)


def payment_screen(ui: UI, order: Order, payment: Payment) -> tuple[str, InlineKeyboardMarkup]:
    text = ui.t(
        "pay.title",
        icon=ui.e("pay.test"),
        method=METHOD_NAMES[payment.method],
        order_id=order.public_id,
        total=ui.money(order.total_tiyin),
    )
    text += "\n\n" + ui.t(
        "order.valid_for",
        icon=ui.e("pay.timer"),
        minutes=ui.runtime.order_expiry_minutes,
        until=ui.time(order.expires_at),
    )
    rows: Rows = []
    if ui.miniapp and payment.pay_url:
        rows.append(
            [
                ui.btn(
                    ui.t("pay.open_page"), web_app=payment.pay_url, icon="pay.test", style="success"
                )
            ]
        )
    rows.append(
        [ui.btn(ui.t("pay.confirm"), Pay(id=payment.id, a="c"), icon="status.ok", style="success")]
    )
    rows.append(
        [ui.btn(ui.t("pay.cancel"), Pay(id=payment.id, a="x"), icon="status.fail", style="danger")]
    )
    rows.append([ui.back(Ord(id=order.id)), ui.home()])
    return text, kb(rows)


def paid_banner(ui: UI, order: Order, *, manual: bool = False) -> tuple[str, InlineKeyboardMarkup]:
    text = ui.t("pay.success", order_id=order.public_id, total=ui.money(order.total_tiyin))
    if manual:
        text += "\n\n" + ui.t("pay.manual")
    return text, kb(
        [
            [ui.btn(ui.t("delivery.subs_btn"), Menu(to="subs"), icon="shop.mine", style="primary")],
            [ui.home()],
        ]
    )


def delivery_message(
    ui: UI, order: Order, delivery: Delivery, sub: Subscription | None
) -> tuple[str, InlineKeyboardMarkup]:
    lines = [
        ui.t(
            "delivery.title",
            icon=ui.e("status.gift"),
            order_id=order.public_id,
            name=order_name(ui, order),
        ),
        "",
        ui.t("delivery.creds", creds=delivery.credentials),
    ]
    if sub is not None:
        lines.append(ui.t("delivery.valid_until", date=ui.date(sub.expires_at)))
    if delivery.test_mode:
        lines += ["", ui.t("delivery.test_note")]
    lines += ["", f"<i>{ui.t('delivery.tip')}</i>"]
    rows: Rows = [
        [
            ui.btn(ui.t("delivery.review_btn"), Rev(a="o", order=order.id), icon="misc.star"),
            ui.btn(ui.t("delivery.subs_btn"), Menu(to="subs"), icon="shop.mine"),
        ]
    ]
    return "\n".join(lines), kb(rows)


def order_detail(
    ui: UI, order: Order, *, can_review: bool, back: Hist | Menu
) -> tuple[str, InlineKeyboardMarkup]:
    lines = order_lines(ui, order)
    lines.append("")
    lines.append(ui.t("order.status_label", status=ui.t(f"order.status.{order.status.value}")))
    if order.payment_method:
        lines.append(ui.t("order.method", method=METHOD_NAMES[order.payment_method]))
    lines.append(ui.t("order.created_at", date=ui.when(order.created_at)))
    if order.paid_at:
        lines.append(ui.t("order.paid_at", date=ui.when(order.paid_at)))
    rows: Rows = []
    if order.status is OrderStatus.PENDING:
        rows.append(
            [
                ui.btn(
                    ui.t("order.pay_btn"), Ord(id=order.id, a="v"), icon="shop.buy", style="success"
                )
            ]
        )
    if order.status is OrderStatus.DELIVERED:
        rows.append(
            [
                ui.btn(
                    ui.t("order.show_creds"),
                    Ord(id=order.id, a="cr"),
                    icon="status.gift",
                    style="primary",
                )
            ]
        )
        if can_review:
            rows.append(
                [ui.btn(ui.t("order.leave_review"), Rev(a="o", order=order.id), icon="misc.star")]
            )
    rows.append(
        [
            ui.btn(
                ui.t("order.buy_again"),
                Prod(id=order.product_id, cat=-2),
                icon="shop.buy",
                style="success",
            )
        ]
    )
    rows.append(ui.nav_row(back))
    return "\n".join(lines), kb(rows)
