"""Buying: order screen, promo codes, payment (demo), cancellation, history lookup."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from pro_service.bot.callbacks import Buy, Hist, Menu, Ord, Pay, Prod
from pro_service.bot.navigation import present, prompt_screen
from pro_service.bot.screens import account
from pro_service.bot.screens import orders as screens
from pro_service.bot.states import FindOrder, Promo
from pro_service.bot.ui import UI, kb, send
from pro_service.core.exceptions import AppError
from pro_service.db.models import Order, PromoCode, User
from pro_service.domain.enums import OrderStatus, PaymentMethod
from pro_service.services.registry import Services

router = Router(name="orders")

METHOD_BY_ACTION = {"pm": PaymentMethod.PAYME, "cl": PaymentMethod.CLICK}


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
    if order.status is OrderStatus.PENDING:
        settings = await services.container.runtime.get()
        screen = screens.pending_order(
            ui, order, settings.payment_methods, await _promo(services, order)
        )
    else:
        can_review = await services.reviews.can_review(user.id, order.id)
        screen = screens.order_detail(ui, order, can_review=can_review, back=Hist())
    if new_message:
        assert event.bot is not None
        message = await send(event.bot, user.id, *screen)
    else:
        message = await present(event, screen, services=services, user_id=user.id)
    if order.status is OrderStatus.PENDING:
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
    query: CallbackQuery, callback_data: Ord, ui: UI, services: Services, user: User
) -> None:
    await query.answer()
    order = await services.checkout.get_order(callback_data.id, user.id)
    if order.status is OrderStatus.PENDING and order.expires_at <= services.checkout.clock():
        await services.checkout.expire_due()
        order = await services.checkout.get_order(callback_data.id, user.id)
    await render_order(query, order, ui=ui, services=services, user=user)


@router.callback_query(Ord.filter(F.a.in_(METHOD_BY_ACTION)))
async def choose_method(
    query: CallbackQuery, callback_data: Ord, ui: UI, services: Services, user: User
) -> None:
    try:
        payment = await services.checkout.start_payment(
            callback_data.id, user.id, METHOD_BY_ACTION[callback_data.a]
        )
    except AppError as exc:
        if exc.code == "order_expired":
            order = await services.checkout.get_order(callback_data.id, user.id)
            await query.answer(ui.t("order.expired", order_id=order.public_id), show_alert=True)
            await render_order(query, order, ui=ui, services=services, user=user)
            return
        raise
    await query.answer()
    order = await services.checkout.get_order(callback_data.id, user.id)
    message = await present(
        query, screens.payment_screen(ui, order, payment), services=services, user_id=user.id
    )
    await services.checkout.remember_message(order.id, user.id, message.message_id)


@router.callback_query(Pay.filter(F.a == "c"))
async def confirm_payment(
    query: CallbackQuery, callback_data: Pay, ui: UI, services: Services, user: User
) -> None:
    await query.answer(ui.t("common.processing"))
    external_id = await _external_id(services, callback_data.id, user.id)
    # Same flow as a real provider webhook; the notifier updates this message and
    # sends the credentials as a separate message.
    await services.checkout.demo_confirm(external_id, user.id)


@router.callback_query(Pay.filter(F.a == "x"))
async def cancel_payment(
    query: CallbackQuery, callback_data: Pay, ui: UI, services: Services, user: User
) -> None:
    external_id = await _external_id(services, callback_data.id, user.id)
    order = await services.checkout.demo_cancel(external_id, user.id)
    await query.answer(ui.t("pay.cancelled"))
    order = await services.checkout.get_order(order.id, user.id)
    await render_order(query, order, ui=ui, services=services, user=user)


async def _external_id(services: Services, payment_id: int, user_id: int) -> str:
    return (await services.checkout.payment_of_user(payment_id, user_id)).external_id


@router.callback_query(Ord.filter(F.a == "x"))
async def cancel_order(
    query: CallbackQuery, callback_data: Ord, ui: UI, services: Services, user: User
) -> None:
    order = await services.checkout.cancel_order(callback_data.id, user.id)
    await query.answer()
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
