"""Outgoing notifications. Used by the bot, the API and the scheduled jobs.

Only needs an aiogram :class:`Bot` (an HTTP client), not the dispatcher, so any
process can send the same, localized messages.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable, Sequence
from html import escape
from typing import Any

from aiogram import Bot
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNotFound,
    TelegramRetryAfter,
)
from aiogram.types import BufferedInputFile, InlineKeyboardMarkup, Message

from pro_service.bot.callbacks import Ful, Hum, Menu, Prod, Rcp, ReviewMod, Sub, Ticket
from pro_service.bot.context import UIFactory
from pro_service.bot.screens import orders as order_screens
from pro_service.bot.ui import UI, Markup, Rows, kb, send
from pro_service.core.logging import get_logger
from pro_service.db.models import (
    HumoTransaction,
    Order,
    Product,
    Receipt,
    Review,
    Subscription,
    User,
)
from pro_service.delivery.base import Delivery
from pro_service.domain.enums import AdminRole, DeliveryType, MediaType, ReceiptStatus
from pro_service.humo.health import Health
from pro_service.services.accounts import RegistrationResult
from pro_service.services.checkout import PaymentOutcome, ReviewResult
from pro_service.services.registry import Services
from pro_service.services.subscriptions import Reminder
from pro_service.services.support import TicketPost

log = get_logger(__name__)

Builder = Callable[[UI], tuple[str, Markup]]


REJECT_REASONS = ("amount", "unreadable", "not_received", "duplicate")


def _file_id_of(message: Message) -> str | None:
    if message.photo:
        return message.photo[-1].file_id
    if message.document:
        return message.document.file_id
    return None


def user_label(user: User | None) -> str:
    if user is None:
        return "—"
    handle = f" @{user.username}" if user.username else ""
    return f"{escape(user.display_name)}{handle} · <code>{user.id}</code>"


class Notifier:
    def __init__(self, bot: Bot, services: Services) -> None:
        self.bot = bot
        self.s = services
        self.ui = UIFactory(services)
        self._redis = services.container.redis

    # ------------------------------------------------------------------ transport

    async def deliver(
        self,
        chat_id: int,
        text: str,
        markup: Markup = None,
        *,
        photo: str | None = None,
        **kwargs: Any,
    ) -> Message | None:
        for attempt in range(2):
            try:
                if photo:
                    return await self.bot.send_photo(
                        chat_id, photo, caption=text, reply_markup=markup, **kwargs
                    )
                return await send(self.bot, chat_id, text, markup, **kwargs)
            except TelegramRetryAfter as exc:
                if attempt:
                    raise
                await asyncio.sleep(exc.retry_after + 0.5)
            except TelegramForbiddenError:
                await self.s.accounts.mark_blocked(chat_id)
                log.info("notify.blocked", chat_id=chat_id)
                return None
            except (TelegramBadRequest, TelegramNotFound) as exc:
                log.warning("notify.failed", chat_id=chat_id, error=exc.message)
                return None
        return None

    async def to_user(self, user_id: int, build: Builder, **kwargs: Any) -> Message | None:
        ui = await self.ui.for_user(user_id)
        text, markup = build(ui)
        return await self.deliver(user_id, text, markup, **kwargs)

    async def to_admins(
        self, build: Builder, *, minimum: AdminRole = AdminRole.SUPPORT, **kwargs: Any
    ) -> None:
        for admin_id in await self.s.accounts.admin_ids(minimum):
            await self.to_user(admin_id, build, **kwargs)

    async def once(self, key: str, ttl: int) -> bool:
        """Rate-limit helper: ``True`` the first time ``key`` is seen within ``ttl`` seconds."""
        return bool(await self._redis.set(f"ps:once:{key}", "1", ex=ttl, nx=True))

    # ------------------------------------------------------------------ events

    async def on_payment(self, outcome: PaymentOutcome) -> None:
        """An admin approved a receipt: tell the customer, deliver, inform admins."""
        if outcome.already_processed:
            return
        order = outcome.order
        ui = await self.ui.for_user(order.user_id)

        # 1. The payment result is a new message; the order message only loses its buttons.
        await self._retire_order_buttons(order)
        banner_text, banner_kb = order_screens.paid_banner(
            ui, order, preparing=outcome.delivery is None
        )
        await self.deliver(order.user_id, banner_text, banner_kb)

        # 2. Credentials always arrive as a new message (it must never be edited away).
        if outcome.delivery is not None:
            text, markup = order_screens.delivery_message(
                ui, order, outcome.delivery, outcome.subscription
            )
            await self.deliver(order.user_id, text, markup, protect_content=True)

        # 3. Admins.
        def admin_order(aui: UI) -> tuple[str, Markup]:
            return aui.t(
                "admin.order_new",
                order_id=order.public_id,
                product=escape(
                    f"{aui.pick(order.product_name)} · {aui.duration(order.product.duration_days)}"
                ),
                total=aui.money(outcome.payment.amount_tiyin),
                method=aui.t(
                    "admin.method_humo"
                    if outcome.payment.provider == "humo"
                    else "admin.method_card"
                ),
                user=user_label(order.user),
                stock=outcome.stock_left if outcome.stock_left is not None else "—",
            ), None

        await self.to_admins(admin_order, minimum=AdminRole.ADMIN)
        if outcome.needs_manual_delivery:
            product = ui.pick(order.product_name)
            await self.to_admins(
                lambda a: (
                    a.t("admin.manual_delivery", order_id=order.public_id, product=escape(product)),
                    kb(
                        [
                            [
                                a.btn(
                                    a.t("admin.deliver_btn"),
                                    Ful(id=order.id, a="dm"),
                                    icon="status.gift",
                                    style="primary",
                                )
                            ]
                        ]
                    ),
                ),
                minimum=AdminRole.ADMIN,
            )
        elif outcome.low_stock:
            settings = await self.s.container.runtime.get()
            if settings.low_stock_alerts and await self.once(
                f"lowstock:{order.product_id}", 6 * 3600
            ):
                await self.to_admins(
                    lambda a: (
                        a.t(
                            "admin.low_stock",
                            product=escape(a.pick(order.product_name)),
                            n=outcome.stock_left or 0,
                        ),
                        None,
                    ),
                    minimum=AdminRole.ADMIN,
                )

        # 4. Referrer.
        if outcome.referrer_id:
            name = escape((order.user.display_name if order.user else "").split(" ")[0] or "—")
            await self.to_user(
                outcome.referrer_id,
                lambda r: (
                    r.t("referral.purchase", name=name, points=outcome.referrer_points),
                    None,
                ),
            )

    async def _retire_order_buttons(self, order: Order) -> None:
        if order.bot_message_id:
            with contextlib.suppress(TelegramBadRequest, TelegramNotFound, TelegramForbiddenError):
                await self.bot.edit_message_reply_markup(
                    chat_id=order.user_id, message_id=order.bot_message_id, reply_markup=None
                )

    # ------------------------------------------------------------------ receipts

    def _receipt_caption(self, aui: UI, order: Order, receipt: Receipt) -> str:
        product = f"{aui.pick(order.product_name)} · {aui.duration(order.product.duration_days)}"
        card = order.card_snapshot or {}
        number = str(card.get("number", ""))
        return aui.t(
            "admin.receipt_new",
            order_id=order.public_id,
            product=escape(product),
            total=aui.money(order.total_tiyin),
            card=f"•••• {number[-4:]}" if number else "—",
            user=user_label(order.user),
            time=aui.when(receipt.created_at),
        )

    def review_markup(self, aui: UI, order_id: int) -> InlineKeyboardMarkup:
        return kb(
            [
                [
                    aui.btn(
                        aui.t("admin.approve_btn"),
                        Rcp(id=order_id, a="ok"),
                        icon="status.ok",
                        style="success",
                    ),
                    aui.btn(
                        aui.t("admin.reject_btn"),
                        Rcp(id=order_id, a="no"),
                        icon="status.fail",
                        style="danger",
                    ),
                ]
            ]
        )

    def reason_markup(self, aui: UI, order_id: int) -> InlineKeyboardMarkup:
        rows: Rows = [
            [aui.btn(aui.t(f"admin.reject_reason.{key}"), Rcp(id=order_id, a="r", n=i))]
            for i, key in enumerate(REJECT_REASONS)
        ]
        rows.append([aui.btn(aui.t("admin.reject_custom"), Rcp(id=order_id, a="c"))])
        rows.append([aui.back(Rcp(id=order_id, a="bk"))])
        return kb(rows)

    async def on_receipt(self, order: Order, receipt: Receipt) -> None:
        """Every admin (role admin or higher) gets the receipt with Approve / Reject."""
        file_id = receipt.file_id
        upload: BufferedInputFile | None = None
        if file_id is None and receipt.file_path:
            data, _ = await self.s.receipts.read(receipt.file_path)
            upload = BufferedInputFile(data, filename=receipt.file_name or "receipt")
        sent: list[list[int]] = []
        for admin_id in await self.s.accounts.admin_ids(AdminRole.ADMIN):
            aui = await self.ui.for_user(admin_id)
            caption = self._receipt_caption(aui, order, receipt)
            markup = self.review_markup(aui, order.id)
            media = file_id or upload
            message: Message | None
            if media is None:
                message = await self.deliver(admin_id, caption, markup)
            else:
                message = await self._send_media(admin_id, media, receipt.kind, caption, markup)
            if message is None:
                continue
            sent.append([admin_id, message.message_id, 1 if media is not None else 0])
            if file_id is None and message is not None:
                file_id = _file_id_of(message)
                if file_id:
                    upload = None
        await self.s.checkout.update_receipt(receipt.id, file_id=file_id, admin_messages=sent)

    async def _send_media(
        self,
        chat_id: int,
        media: str | BufferedInputFile,
        kind: str,
        caption: str,
        markup: InlineKeyboardMarkup,
    ) -> Message | None:
        try:
            if kind == "photo":
                return await self.bot.send_photo(
                    chat_id, media, caption=caption, reply_markup=markup
                )
            return await self.bot.send_document(
                chat_id, media, caption=caption, reply_markup=markup
            )
        except TelegramForbiddenError:
            return None
        except (TelegramBadRequest, TelegramNotFound) as exc:
            log.warning("notify.receipt_failed", chat_id=chat_id, error=exc.message)
            # The file could not be sent (e.g. an odd format): the text still goes out.
            return await self.deliver(chat_id, caption, markup)

    async def on_receipt_reviewed(self, result: ReviewResult) -> None:
        """Update every admin's copy so nobody acts twice; tell the customer if rejected."""
        order, receipt = result.order, result.receipt
        if receipt is None:
            return
        reviewer = await self.admin_name(result.reviewer_id)
        approved = receipt.status is ReceiptStatus.APPROVED
        for entry in receipt.admin_messages:
            chat_id, message_id = int(entry[0]), int(entry[1])
            is_media = len(entry) > 2 and bool(entry[2])
            aui = await self.ui.for_user(chat_id)
            if approved:
                verdict = aui.t("admin.receipt_approved", admin=reviewer)
            else:
                verdict = aui.t(
                    "admin.receipt_rejected",
                    admin=reviewer,
                    reason=escape(receipt.reject_reason or "—"),
                )
            text = f"{self._receipt_caption(aui, order, receipt)}\n\n{verdict}"
            with contextlib.suppress(TelegramBadRequest, TelegramNotFound, TelegramForbiddenError):
                if is_media:
                    await self.bot.edit_message_caption(
                        chat_id=chat_id, message_id=message_id, caption=text, reply_markup=None
                    )
                else:
                    await self.bot.edit_message_text(
                        text=text, chat_id=chat_id, message_id=message_id, reply_markup=None
                    )
        if not approved and result.handled:
            await self.to_user(order.user_id, lambda ui: order_screens.payment_rejected(ui, order))

    async def on_receipt_reminder(self, receipt: Receipt) -> None:
        order = receipt.order
        settings = await self.s.container.runtime.get()
        sent: list[list[int]] = []
        for admin_id in await self.s.accounts.admin_ids(AdminRole.ADMIN):
            aui = await self.ui.for_user(admin_id)
            text = aui.t(
                "admin.receipt_reminder",
                order_id=order.public_id,
                minutes=settings.receipt_reminder_minutes,
                total=aui.money(order.total_tiyin),
            )
            message = await self.deliver(admin_id, text, self.review_markup(aui, order.id))
            if message is not None:
                sent.append([admin_id, message.message_id, 0])
        await self.s.checkout.update_receipt(receipt.id, admin_messages=sent)

    async def admin_name(self, admin_id: int | None) -> str:
        if admin_id is None:
            return "—"
        async with self.s.container.uow() as uow:
            user = await uow.users.get(admin_id)
        return escape(user.display_name) if user else str(admin_id)

    # ------------------------------------------------------------------ fulfilment

    async def on_delivered(
        self, order: Order, delivery: Delivery, subscription: Subscription | None
    ) -> None:
        """FulfilmentListener: the code / credentials as a new, protected message."""
        await self.to_user(
            order.user_id,
            lambda ui: order_screens.delivery_message(ui, order, delivery, subscription),
            protect_content=True,
        )

    async def on_attention(
        self, order: Order, reason: str, detail: str | None, *, first: bool
    ) -> None:
        """FulfilmentListener: calm word to the customer, the facts to admins."""
        if first:
            await self.to_user(order.user_id, lambda ui: order_screens.preparing_notice(ui, order))
        async with self.s.container.uow() as uow:
            fresh = await uow.orders.get(order.id)
        if fresh is not None:
            order = fresh

        def build(aui: UI) -> tuple[str, Markup]:
            text = aui.t(
                "admin.attention",
                order_id=order.public_id,
                product=escape(aui.pick(order.product_name)),
                total=aui.money(order.total_tiyin),
                user=user_label(order.user),
                reason=aui.t(f"admin.attention_reason.{reason}")
                if aui.tr.has(f"admin.attention_reason.{reason}", aui.lang)
                else escape(reason),
                detail=escape(detail or "—")[:300],
            )
            rows: Rows = []
            if order.product.delivery_type is not DeliveryType.MANUAL:
                rows.append(
                    [aui.btn(aui.t("admin.retry_btn"), Ful(id=order.id, a="rt"), style="primary")]
                )
            if reason == "cost_increased":
                rows.append(
                    [
                        aui.btn(
                            aui.t("admin.buy_anyway_btn"), Ful(id=order.id, a="rf"), style="danger"
                        )
                    ]
                )
            rows.append(
                [
                    aui.btn(
                        aui.t("admin.deliver_btn"),
                        Ful(id=order.id, a="dm"),
                        icon="status.gift",
                        style="success",
                    ),
                    aui.btn(aui.t("admin.refund_btn"), Ful(id=order.id, a="rd"), style="danger"),
                ]
            )
            return text, kb(rows)

        await self.to_admins(build, minimum=AdminRole.ADMIN)

    # ------------------------------------------------------------------ HUMO and pricing

    def unmatched_text(self, aui: UI, tx: HumoTransaction) -> str:
        reason = tx.reason or "no_order"
        return aui.t(
            "admin.humo_unmatched",
            amount=aui.money(tx.amount_tiyin),
            card=f"•••• {tx.card_last4}",
            time=aui.when(tx.performed_at or tx.created_at),
            reason=aui.t(f"admin.humo_reason.{reason}")
            if aui.tr.has(f"admin.humo_reason.{reason}", aui.lang)
            else escape(reason),
            suggested=f"BOT-{tx.suggested_order_id}" if tx.suggested_order_id else "—",
        )

    def unmatched_markup(self, aui: UI, tx: HumoTransaction) -> InlineKeyboardMarkup:
        rows: Rows = []
        if tx.suggested_order_id:
            rows.append(
                [
                    aui.btn(
                        aui.t("admin.humo_attach_btn", order_id=f"BOT-{tx.suggested_order_id}"),
                        Hum(id=tx.id, a="at", o=tx.suggested_order_id),
                        style="success",
                    )
                ]
            )
        rows.append([aui.btn(aui.t("admin.humo_attach_other_btn"), Hum(id=tx.id, a="ao"))])
        rows.append(
            [
                aui.btn(aui.t("admin.humo_refunded_btn"), Hum(id=tx.id, a="rf")),
                aui.btn(aui.t("admin.humo_ignore_btn"), Hum(id=tx.id, a="ig"), style="danger"),
            ]
        )
        return kb(rows)

    async def on_unmatched(self, tx: HumoTransaction) -> None:
        """A transfer no order was waiting for: admins decide."""
        await self.to_admins(
            lambda a: (self.unmatched_text(a, tx), self.unmatched_markup(a, tx)),
            minimum=AdminRole.ADMIN,
        )

    async def on_listener_state(self, up: bool, health: Health, *, fallback: bool) -> None:
        def build(aui: UI) -> tuple[str, Markup]:
            if up:
                return aui.t("admin.humo_up", account=escape(health.account or "—")), None
            key = "admin.humo_down_fallback" if fallback else "admin.humo_down_blocked"
            return aui.t(key, error=escape(health.error or health.effective_state)), None

        await self.to_admins(build, minimum=AdminRole.SUPER_ADMIN)

    async def on_unprofitable(self, products: Sequence[Product]) -> None:
        def build(aui: UI) -> tuple[str, Markup]:
            names = "\n".join(
                f"• {escape(aui.pick(p.name))} — {aui.money(p.price_tiyin)}" for p in products[:20]
            )
            return aui.t("admin.unprofitable", n=len(products), products=names), None

        await self.to_admins(build, minimum=AdminRole.SUPER_ADMIN)

    async def on_availability(self, gone: Sequence[Product], back: Sequence[Product]) -> None:
        def build(aui: UI) -> tuple[str, Markup]:
            parts: list[str] = []
            if gone:
                names = ", ".join(escape(aui.pick(p.name)) for p in gone[:20])
                parts.append(aui.t("admin.provider_gone", products=names))
            if back:
                names = ", ".join(escape(aui.pick(p.name)) for p in back[:20])
                parts.append(aui.t("admin.provider_back", products=names))
            return "\n\n".join(parts), None

        await self.to_admins(build, minimum=AdminRole.ADMIN)

    async def on_refunded(self, order: Order) -> None:
        await self.to_user(order.user_id, lambda ui: order_screens.refunded_notice(ui, order))

    async def on_low_balance(self, amount: str, currency: str, threshold: float) -> None:
        if not await self.once("bitrefill-low-balance", 6 * 3600):
            return
        await self.to_admins(
            lambda a: (
                a.t(
                    "admin.bitrefill_low_balance",
                    balance=f"{amount} {currency}",
                    threshold=f"{threshold:g} {currency}",
                ),
                None,
            ),
            minimum=AdminRole.SUPER_ADMIN,
        )

    async def on_registered(self, result: RegistrationResult, points: int) -> None:
        if not (result.referrer_awarded and result.referrer_id):
            return
        name = escape(result.user.display_name.split(" ")[0])
        await self.to_user(
            result.referrer_id,
            lambda r: (r.t("referral.registered", name=name, points=points), None),
        )

    async def on_ticket(self, post: TicketPost) -> None:
        ticket, message = post.ticket, post.message

        def build(aui: UI) -> tuple[str, Markup]:
            text = aui.t(
                "admin.ticket_new",
                ticket=ticket.id,
                user=user_label(ticket.user),
                text=escape(message.text or "📎"),
            )
            markup = kb(
                [
                    [
                        aui.btn(
                            aui.t("admin.ticket_reply_btn"),
                            Ticket(id=ticket.id, a="r"),
                            style="primary",
                        ),
                        aui.btn(
                            aui.t("admin.ticket_close_btn"),
                            Ticket(id=ticket.id, a="c"),
                            style="danger",
                        ),
                    ]
                ]
            )
            return text, markup

        photo = message.media_file_id if message.media_type is MediaType.PHOTO else None
        await self.to_admins(build, photo=photo)

    async def on_ticket_reply(self, post: TicketPost) -> bool:
        ticket, message = post.ticket, post.message

        def build(ui: UI) -> tuple[str, Markup]:
            text = ui.t("support.reply_title", ticket=ticket.id, text=escape(message.text or "📎"))
            markup = kb(
                [
                    [
                        ui.btn(
                            ui.t("support.reply_btn"),
                            Ticket(id=ticket.id, a="u"),
                            icon="menu.support",
                            style="primary",
                        )
                    ]
                ]
            )
            return text, markup

        photo = message.media_file_id if message.media_type is MediaType.PHOTO else None
        return await self.to_user(ticket.user_id, build, photo=photo) is not None

    async def on_ticket_closed(self, ticket_id: int, user_id: int) -> None:
        await self.to_user(user_id, lambda ui: (ui.t("support.closed", ticket=ticket_id), None))

    async def on_review(
        self, review: Review, user: User | None, product_name: dict[str, str]
    ) -> None:
        def build(aui: UI) -> tuple[str, InlineKeyboardMarkup]:
            text = aui.t(
                "admin.review_new",
                rating=review.rating,
                product=escape(aui.pick(product_name)),
                user=user_label(user),
                text=escape(review.text or "—"),
            )
            markup = kb(
                [
                    [
                        aui.btn(
                            aui.t("admin.review_approve"),
                            ReviewMod(id=review.id, ok=1),
                            style="success",
                        ),
                        aui.btn(
                            aui.t("admin.review_reject"),
                            ReviewMod(id=review.id, ok=0),
                            style="danger",
                        ),
                    ]
                ]
            )
            return text, markup

        await self.to_admins(build, minimum=AdminRole.ADMIN)

    # ------------------------------------------------------------------ scheduled jobs

    async def on_order_expired(self, order: Order) -> None:
        """The order message keeps its text; its pay buttons give way to «Choose again»."""
        if not order.bot_message_id:
            return
        ui = await self.ui.for_user(order.user_id)
        markup = kb(
            [[ui.btn(ui.t("order.choose_again_btn"), Prod(id=order.product_id), icon="shop.buy")]]
        )
        with contextlib.suppress(TelegramBadRequest, TelegramNotFound, TelegramForbiddenError):
            await self.bot.edit_message_reply_markup(
                chat_id=order.user_id, message_id=order.bot_message_id, reply_markup=markup
            )

    def _subscription_message(
        self, ui: UI, sub: Subscription, key: str, **kwargs: Any
    ) -> tuple[str, Markup]:
        name = f"{ui.pick(sub.product.name)} · {ui.duration(sub.product.duration_days)}"
        text = ui.t(
            key,
            icon=ui.emoji.custom_html(sub.product.custom_emoji_id, sub.product.emoji),
            name=escape(name),
            date=ui.date(sub.expires_at),
            **kwargs,
        )
        rows = [
            [
                ui.btn(
                    ui.t("subs.renew_now_btn"),
                    Sub(id=sub.id, a="r"),
                    icon="nav.refresh",
                    style="success",
                )
            ]
        ]
        rows.append([ui.btn(ui.t("catalog.mine"), Menu(to="subs"), icon="shop.mine")])
        return text, kb(rows)

    async def on_subscription_reminder(self, reminder: Reminder) -> None:
        sub = reminder.subscription
        key = "subs.reminder_autorenew" if sub.auto_renew else "subs.reminder"
        await self.to_user(
            sub.user_id,
            lambda ui: self._subscription_message(ui, sub, key, days=reminder.days_left),
        )

    async def on_subscription_ended(self, sub: Subscription) -> None:
        await self.to_user(
            sub.user_id, lambda ui: self._subscription_message(ui, sub, "subs.ended")
        )

    async def on_error(self, error: BaseException, context: str) -> None:
        if not await self.once("error-notify", 60):
            return
        text = escape(f"{type(error).__name__}: {error}")[:500]
        await self.to_admins(
            lambda a: (a.t("admin.error", error=text, context=escape(context)[:300]), None),
            minimum=AdminRole.SUPER_ADMIN,
        )
