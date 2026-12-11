"""Buying: order screen with the card to pay to, receipt upload, promo codes, history."""

from __future__ import annotations

import contextlib
import io

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from pro_service.bot.callbacks import Buy, Hist, Menu, Ord, Prod
from pro_service.bot.navigation import present, prompt_screen
from pro_service.bot.notifier import Notifier
from pro_service.bot.screens import account
from pro_service.bot.screens import orders as screens
from pro_service.bot.states import FindOrder, Promo, ReceiptUpload
from pro_service.bot.ui import UI, kb, send
from pro_service.core.exceptions import AppError
from pro_service.db.models import Order, PromoCode, User
from pro_service.domain.enums import OPEN_STATUSES, OrderStatus
from pro_service.services.checkout import ReceiptFile
from pro_service.services.receipt_files import EXTENSIONS
from pro_service.services.registry import Services

router = Router(name="orders")


async def _promo(services: Services, order: Order) -> PromoCode | None:
    if not order.promo_code_id:
        return None
    async with services.container.uow() as uow:
        return await uow.promo.get(order.promo_code_id)


async def render_order(
    event: Message | CallbackQuery,
    order: Order,
    *,
    ui: UI,
    services: Services,
    user: User,
    new_message: bool = False,
) -> None:
    if order.status in OPEN_STATUSES:
        screen = screens.pending_order(
            ui,
            order,
            await _promo(services, order),
            receipts=await services.checkout.receipts_allowed(order),
        )
    else:
        can_review = await services.reviews.can_review(user.id, order.id)
        screen = screens.order_detail(ui, order, can_review=can_review, back=Hist())
    if new_message:
        assert event.bot is not None
        message = await send(event.bot, user.id, *screen)
    else:
        message = await present(event, screen, services=services, user_id=user.id)
    if order.status in OPEN_STATUSES:
        await services.checkout.remember_message(order.id, user.id, message.message_id)


@router.callback_query(Buy.filter())
async def buy(
    query: CallbackQuery, callback_data: Buy, ui: UI, services: Services, user: User
) -> None:
    await query.answer(ui.t("common.processing"))
    order = await services.checkout.create_order(
        user.id, callback_data.id, auto_renew=bool(callback_data.ar)
    )
    # A created order is an event: new message; the product card stays as it was.
    await render_order(query, order, ui=ui, services=services, user=user, new_message=True)


@router.callback_query(Ord.filter(F.a.in_({"v", "d"})))
async def view_order(
    query: CallbackQuery,
    callback_data: Ord,
    ui: UI,
    services: Services,
    user: User,
    state: FSMContext,
) -> None:
    await query.answer()
    if await state.get_state() == ReceiptUpload.file.state:
        await state.set_state(None)
    order = await services.checkout.get_order(callback_data.id, user.id)
    if order.status in OPEN_STATUSES and order.expires_at <= services.checkout.clock():
        await services.checkout.expire_due()
        order = await services.checkout.get_order(callback_data.id, user.id)
    await render_order(query, order, ui=ui, services=services, user=user)


# ---------------------------------------------------------------- receipt


@router.callback_query(Ord.filter(F.a == "rc"))
async def ask_receipt(
    query: CallbackQuery,
    callback_data: Ord,
    ui: UI,
    services: Services,
    user: User,
    state: FSMContext,
) -> None:
    order = await services.checkout.get_order(callback_data.id, user.id)
    if order.status in OPEN_STATUSES and order.expires_at <= services.checkout.clock():
        await services.checkout.expire_due()
        order = await services.checkout.get_order(callback_data.id, user.id)
    if order.status not in OPEN_STATUSES:
        await query.answer(
            ui.t("order.status_label", status=screens.status_label(ui, order.status))
        )
        await render_order(query, order, ui=ui, services=services, user=user)
        return
    if not await services.checkout.receipts_allowed(order):
        await query.answer(ui.t("errors.receipt_not_needed"), show_alert=True)
        return
    await query.answer()
    await state.set_state(ReceiptUpload.file)
    await state.update_data(order_id=order.id)
    message = await present(
        query, screens.receipt_prompt(ui, order), services=services, user_id=user.id
    )
    await services.checkout.remember_message(order.id, user.id, message.message_id)


@router.message(ReceiptUpload.file, F.photo | F.document)
async def receive_receipt(
    message: Message,
    ui: UI,
    services: Services,
    user: User,
    state: FSMContext,
    notifier: Notifier,
) -> None:
    data = await state.get_data()
    order_id = int(data.get("order_id", 0))
    assert message.bot is not None
    if message.photo:
        photo = message.photo[-1]
        file_id, kind, name, size = photo.file_id, "photo", None, photo.file_size
    else:
        doc = message.document
        assert doc is not None
        file_id, kind, name, size = doc.file_id, "document", doc.file_name, doc.file_size
        if (doc.mime_type or "") not in EXTENSIONS:
            await message.answer(ui.t("errors.receipt_invalid"))
            return
    if size and size > services.receipts.max_bytes:
        await message.answer(ui.t("errors.receipt_too_large"))
        return
    buffer = io.BytesIO()
    await message.bot.download(file_id, destination=buffer)
    try:
        path, mime = await services.receipts.save(order_id, buffer.getvalue())
        order, receipt = await services.checkout.submit_receipt(
            order_id,
            user.id,
            ReceiptFile(kind=kind, file_id=file_id, file_path=path, file_name=name, mime_type=mime),
        )
    except AppError as exc:
        if exc.code in ("receipt_invalid", "receipt_too_large"):
            await message.answer(ui.t(f"errors.{exc.code}"))
            return  # stay in the state: the customer can send another file
        await state.set_state(None)
        raise
    await state.set_state(None)
    # The prompt's cancel button is stale now; the confirmation is a new message.
    if order.bot_message_id:
        with contextlib.suppress(TelegramBadRequest):
            await message.bot.edit_message_reply_markup(
                chat_id=user.id, message_id=order.bot_message_id, reply_markup=None
            )
    await send(message.bot, user.id, *screens.receipt_received(ui, order))
    await notifier.on_receipt(order, receipt)


@router.message(ReceiptUpload.file)
async def receipt_expected(message: Message, ui: UI) -> None:
    await message.answer(ui.t("pay.receipt_expected"))


@router.callback_query(Ord.filter(F.a == "x"))
async def cancel_order(
    query: CallbackQuery,
    callback_data: Ord,
    ui: UI,
    services: Services,
    user: User,
    state: FSMContext,
) -> None:
    try:
        order = await services.checkout.cancel_order(callback_data.id, user.id)
    except AppError as exc:
        if exc.code == "order_under_review":
            await query.answer(ui.t("errors.order_under_review"), show_alert=True)
            return
        raise
    await query.answer()
    if await state.get_state() == ReceiptUpload.file.state:
        await state.set_state(None)
    if order.status is not OrderStatus.CANCELLED:
        await render_order(query, order, ui=ui, services=services, user=user)
        return
    text = ui.t("order.cancelled", order_id=order.public_id)
    markup = kb(
        [
            [
                ui.btn(
                    ui.t("order.buy_again"),
                    Prod(id=order.product_id, cat=-2),
                    icon="shop.buy",
                    style="success",
                )
            ],
            [ui.home()],
        ]
    )
    await present(query, (text, markup), services=services, user_id=user.id)


@router.callback_query(Ord.filter(F.a == "pr"))
async def ask_promo(
    query: CallbackQuery,
    callback_data: Ord,
    ui: UI,
    services: Services,
    user: User,
    state: FSMContext,
) -> None:
    await query.answer()
    await state.set_state(Promo.code)
    await state.update_data(order_id=callback_data.id)
    text, _ = prompt_screen(ui, ui.t("order.promo_prompt"))
    markup = kb(
        [
            [
                ui.btn(
                    ui.t("common.cancel"),
                    Ord(id=callback_data.id),
                    icon="status.fail",
                    style="danger",
                )
            ]
        ]
    )
    await present(query, (text, markup), services=services, user_id=user.id)


@router.message(Promo.code, F.text)
async def apply_promo(
    message: Message, ui: UI, services: Services, user: User, state: FSMContext
) -> None:
    data = await state.get_data()
    order_id = int(data.get("order_id", 0))
    try:
        order = await services.checkout.apply_promo(order_id, user.id, message.text or "")
    except AppError as exc:
        if exc.code.startswith("promo"):
            await message.answer(ui.t(f"errors.{exc.code}", **exc.params))
            return  # stay in the state so the user can retry
        raise
    await state.set_state(None)
    await message.answer(ui.t("order.promo_applied"))
    await render_order(message, order, ui=ui, services=services, user=user)


@router.callback_query(Ord.filter(F.a == "px"))
async def remove_promo(
    query: CallbackQuery, callback_data: Ord, ui: UI, services: Services, user: User
) -> None:
    order = await services.checkout.apply_promo(callback_data.id, user.id, None)
    await query.answer(ui.t("order.promo_removed"))
    await render_order(query, order, ui=ui, services=services, user=user)


@router.callback_query(Ord.filter(F.a == "cr"))
async def show_credentials(
    query: CallbackQuery, callback_data: Ord, ui: UI, services: Services, user: User
) -> None:
    await query.answer()
    bundle = await services.checkout.delivered(callback_data.id, user.id)
    text, markup = screens.delivery_message(ui, bundle.order, bundle.delivery, bundle.subscription)
    assert query.bot is not None
    # Credentials are a new, copy-protected message, never an edit of a menu.
    await send(query.bot, user.id, text, markup, protect_content=True)


# ---------------------------------------------------------------- history


@router.callback_query(Hist.filter())
async def history(
    query: CallbackQuery, callback_data: Hist, ui: UI, services: Services, user: User
) -> None:
    await query.answer()
    page = await services.checkout.history(user.id, status=callback_data.f, page=callback_data.page)
    await present(
        query, account.history(ui, page, callback_data.f), services=services, user_id=user.id
    )


@router.message(FindOrder.order_id, F.text)
async def find_order(
    message: Message, ui: UI, services: Services, user: User, state: FSMContext
) -> None:
    try:
        order = await services.checkout.find_order(message.text or "", user.id)
    except AppError as exc:
        text = ui.t(f"errors.{exc.code}", **exc.params)
        markup = kb(
            [
                [
                    ui.btn(
                        ui.t("common.cancel"),
                        Menu(to="history"),
                        icon="status.fail",
                        style="danger",
                    )
                ]
            ]
        )
        await present(
            message,
            (f"{text}\n\n{ui.t('history.find_prompt')}", markup),
            services=services,
            user_id=user.id,
        )
        return
    await state.set_state(None)
    can_review = await services.reviews.can_review(user.id, order.id)
    screen = screens.order_detail(ui, order, can_review=can_review, back=Menu(to="history"))
    await present(message, screen, services=services, user_id=user.id)
