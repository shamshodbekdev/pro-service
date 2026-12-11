"""Order, card payment, receipt and delivery screens (ADR-0015)."""

from __future__ import annotations

from html import escape

from aiogram.types import InlineKeyboardMarkup

from pro_service.bot.callbacks import Hist, Menu, Ord, Prod, Rev
from pro_service.bot.ui import UI, Rows, kb
from pro_service.db.models import Order, PromoCode, Subscription
from pro_service.delivery.base import Delivery
from pro_service.domain.enums import OrderStatus, PayFlow
from pro_service.services.cards import format_number

CARD_TYPES = {
    "humo": "HUMO",
    "uzcard": "UZCARD",
    "visa": "VISA",
    "mastercard": "Mastercard",
    "other": "",
}


def order_name(ui: UI, order: Order) -> str:
    return f"{ui.pick(order.product_name)} · {ui.duration(order.product.duration_days)}"


def status_label(ui: UI, status: OrderStatus) -> str:
    return ui.t(f"order.status.{status.value}")


def order_lines(ui: UI, order: Order, promo: PromoCode | None = None) -> list[str]:
    lines = [
        ui.t("order.title", order_id=order.public_id),
        "",
        ui.t("order.product", name=escape(order_name(ui, order))),
    ]
    if order.discount_tiyin:
        lines.append(ui.t("order.price", price=ui.money(order.price_tiyin)))
        lines.append(
            ui.t(
                "order.discount",
                code=escape(promo.code) if promo else "promo",
                amount=ui.money(order.discount_tiyin),
            )
        )
    lines.append(ui.t("order.total", total=ui.money(order.total_tiyin)))
    if order.renewal_of_id:
        lines.append(ui.t("order.renewal"))
    elif order.auto_renew:
        lines.append(ui.t("order.autorenew"))
    return lines


def card_lines(ui: UI, order: Order) -> list[str]:
    card = order.card_snapshot or {}
    kind = CARD_TYPES.get(str(card.get("card_type", "")), "")
    bank = str(card.get("bank") or "")
    label = " · ".join(x for x in (kind, bank) if x)
    return [
        ui.t("pay.card_title", icon=ui.e("misc.money"), label=escape(label)),
        f"<code>{format_number(str(card.get('number', '')))}</code>",
        ui.t("pay.card_holder", name=escape(str(card.get("holder_name", "")))),
    ]


def pending_order(
    ui: UI, order: Order, promo: PromoCode | None = None, *, receipts: bool = True
) -> tuple[str, InlineKeyboardMarkup]:
    """Awaiting payment (or a rejected receipt): amount, card, instructions, deadline.

    Automatic orders (ADR-0018) show the exact amount to copy and a clear warning: only
    that amount is recognised. ``receipts`` adds the «send receipt» button.
    """
    auto = order.pay_flow is PayFlow.AUTO
    lines = order_lines(ui, order, promo)
    if order.status is OrderStatus.REJECTED:
        lines += [
            "",
            ui.t(
                "pay.rejected",
                icon=ui.e("status.warn"),
                reason=escape(order.reject_reason or "—"),
            ),
        ]
    if auto:
        lines += [
            "",
            ui.t("pay.exact_amount", amount=ui.money(order.amount_due)),
            f"<code>{order.amount_due // 100}</code>",
            "",
            *card_lines(ui, order),
            "",
            ui.t("pay.exact_warning", icon=ui.e("status.warn")),
            ui.t("pay.auto_hint"),
        ]
    else:
        lines += [
            "",
            ui.t("pay.amount", amount=ui.money(order.amount_due)),
            "",
            *card_lines(ui, order),
            "",
            escape(ui.runtime.text("payment_instructions", ui.lang)),
        ]
    lines += [
        "",
        ui.t(
            "pay.deadline_auto" if auto and not receipts else "pay.deadline",
            icon=ui.e("pay.timer"),
            minutes=ui.runtime.order_expiry_minutes,
            until=ui.time(order.expires_at),
        ),
    ]
    rows: Rows = []
    if receipts:
        rows.append(
            [
                ui.btn(
                    ui.t("pay.send_receipt_btn"),
                    Ord(id=order.id, a="rc"),
                    icon="menu.history",
                    style="primary" if auto else "success",
                )
            ]
        )
    if order.status is OrderStatus.AWAITING_PAYMENT:
        if order.discount_tiyin:
            rows.append(
                [ui.btn(ui.t("order.promo_remove"), Ord(id=order.id, a="px"), icon="shop.promo")]
            )
        else:
            rows.append(
                [ui.btn(ui.t("order.promo_btn"), Ord(id=order.id, a="pr"), icon="shop.promo")]
            )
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


def receipt_prompt(ui: UI, order: Order) -> tuple[str, InlineKeyboardMarkup]:
    text = ui.t(
        "pay.receipt_prompt",
        icon=ui.e("menu.history"),
        order_id=order.public_id,
        amount=ui.money(order.amount_due),
    )
    markup = kb(
        [[ui.btn(ui.t("common.cancel"), Ord(id=order.id), icon="status.fail", style="danger")]]
    )
    return text, markup


def receipt_received(ui: UI, order: Order) -> tuple[str, InlineKeyboardMarkup]:
    text = ui.t("pay.receipt_received", icon=ui.e("status.wait"), order_id=order.public_id)
    return text, kb([[ui.btn(ui.t("order.view_btn"), Ord(id=order.id), icon="menu.history")]])


def payment_rejected(ui: UI, order: Order) -> tuple[str, InlineKeyboardMarkup]:
    """New message: the admin refused the receipt; the customer may try again."""
    text = ui.t(
        "pay.rejected_notice",
        icon=ui.e("status.fail"),
        order_id=order.public_id,
        reason=escape(order.reject_reason or "—"),
        until=ui.time(order.expires_at),
    )
    rows: Rows = [
        [
            ui.btn(
                ui.t("pay.send_new_receipt_btn"),
                Ord(id=order.id, a="rc"),
                icon="menu.history",
                style="success",
            )
        ],
        [
            ui.btn(
                ui.t("order.cancel_btn"),
                Ord(id=order.id, a="x"),
                icon="status.fail",
                style="danger",
            )
        ],
    ]
    return text, kb(rows)


def paid_banner(ui: UI, order: Order, *, preparing: bool) -> tuple[str, InlineKeyboardMarkup]:
    text = ui.t(
        "pay.success",
        icon=ui.e("status.ok"),
        order_id=order.public_id,
        total=ui.money(order.amount_due),
    )
    if preparing:
        text += "\n\n" + ui.t("pay.preparing", icon=ui.e("status.wait"))
    return text, kb(
        [
            [ui.btn(ui.t("order.view_btn"), Ord(id=order.id), icon="menu.history")],
            [ui.home()],
        ]
    )


def preparing_notice(ui: UI, order: Order) -> tuple[str, InlineKeyboardMarkup]:
    text = ui.t("delivery.preparing", icon=ui.e("status.wait"), order_id=order.public_id)
    return text, kb([[ui.btn(ui.t("order.view_btn"), Ord(id=order.id), icon="menu.history")]])


def refunded_notice(ui: UI, order: Order) -> tuple[str, InlineKeyboardMarkup]:
    text = ui.t(
        "order.refunded_notice",
        order_id=order.public_id,
        total=ui.money(order.total_tiyin),
    )
    return text, kb([[ui.btn(ui.t("order.view_btn"), Ord(id=order.id), icon="menu.history")]])


def delivery_message(
    ui: UI, order: Order, delivery: Delivery, sub: Subscription | None
) -> tuple[str, InlineKeyboardMarkup]:
    lines = [
        ui.t(
            "delivery.title",
            icon=ui.e("status.gift"),
            order_id=order.public_id,
            name=escape(order_name(ui, order)),
        ),
        "",
        ui.t("delivery.creds", creds=escape(delivery.credentials)),
    ]
    if sub is not None:
        lines.append(ui.t("delivery.valid_until", date=ui.date(sub.expires_at)))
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
    lines.append(ui.t("order.status_label", status=status_label(ui, order.status)))
    if order.status is OrderStatus.PENDING_REVIEW:
        lines.append(ui.t("order.review_hint"))
    elif order.status in (OrderStatus.DELIVERING, OrderStatus.NEEDS_ATTENTION, OrderStatus.PAID):
        lines.append(ui.t("delivery.preparing_short"))
    lines.append(ui.t("order.created_at", date=ui.when(order.created_at)))
    if order.paid_at:
        lines.append(ui.t("order.paid_at", date=ui.when(order.paid_at)))
    rows: Rows = []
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
    if order.status is OrderStatus.PENDING_REVIEW:
        rows.append([ui.btn(ui.t("common.refresh"), Ord(id=order.id), icon="nav.refresh")])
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
