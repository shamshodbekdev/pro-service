"""Outgoing notifications. Used by the bot, the API (demo payments) and the worker.

Only needs an aiogram :class:`Bot` (an HTTP client), not the dispatcher, so any
process can send the same, localized messages.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable
from html import escape
from typing import Any

from aiogram import Bot
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNotFound,
    TelegramRetryAfter,
)
from aiogram.types import InlineKeyboardMarkup, Message

from pro_service.bot.callbacks import Menu, Prod, ReviewMod, Sub, Ticket
from pro_service.bot.context import UIFactory
from pro_service.bot.screens import orders as order_screens
from pro_service.bot.ui import UI, Markup, kb, send
from pro_service.core.logging import get_logger
from pro_service.db.models import Order, Review, Subscription, User
from pro_service.domain.enums import AdminRole, MediaType
from pro_service.services.accounts import RegistrationResult
from pro_service.services.checkout import PaymentOutcome
from pro_service.services.registry import Services
from pro_service.services.subscriptions import Reminder
from pro_service.services.support import TicketPost

log = get_logger(__name__)

Builder = Callable[[UI], tuple[str, Markup]]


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
        if outcome.already_processed:
            return
        order = outcome.order
        ui = await self.ui.for_user(order.user_id)

        # 1. The payment result is a new message. The order message keeps its text; only its
        #    pay buttons are retired so nothing stale stays clickable.
        if order.bot_message_id:
            with contextlib.suppress(TelegramBadRequest):
                await self.bot.edit_message_reply_markup(
                    chat_id=order.user_id, message_id=order.bot_message_id, reply_markup=None
                )
        banner_text, banner_kb = order_screens.paid_banner(
            ui, order, manual=outcome.needs_manual_delivery
        )
        await self.deliver(order.user_id, banner_text, banner_kb)

        # 2. Credentials always arrive as a new message (it must never be edited away).
        if outcome.delivery is not None:
            text, markup = order_screens.delivery_message(
                ui, order, outcome.delivery, outcome.subscription
            )
            await self.deliver(order.user_id, text, markup, protect_content=True)

        # 3. Admins.
        product = ui.pick(order.product_name)
        method = (
            order_screens.METHOD_NAMES.get(order.payment_method) if order.payment_method else "—"
        )

        def admin_order(aui: UI) -> tuple[str, Markup]:
            return aui.t(
                "admin.order_new",
                order_id=order.public_id,
                product=escape(
                    f"{aui.pick(order.product_name)} · {aui.duration(order.product.duration_days)}"
                ),
                total=aui.money(order.total_tiyin)
                + (" 🧪" if outcome.payment.provider == "demo" else ""),
                method=method or "—",
                user=user_label(order.user),
                stock=outcome.stock_left if outcome.stock_left is not None else "—",
            ), None

        await self.to_admins(admin_order, minimum=AdminRole.ADMIN)
        if outcome.needs_manual_delivery:
            await self.to_admins(
                lambda a: (
                    a.t("admin.manual_delivery", order_id=order.public_id, product=escape(product)),
                    None,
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

    async def on_manual_delivery(self, outcome: PaymentOutcome) -> None:
        """An admin delivered a paid order by hand: credentials go out as a new message."""
        if outcome.delivery is None:
            return
        order = outcome.order
        ui = await self.ui.for_user(order.user_id)
        text, markup = order_screens.delivery_message(
            ui, order, outcome.delivery, outcome.subscription
        )
        await self.deliver(order.user_id, text, markup, protect_content=True)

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
