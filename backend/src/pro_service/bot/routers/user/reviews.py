from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from pro_service.bot.callbacks import Rev
from pro_service.bot.navigation import build_reviews, present
from pro_service.bot.notifier import Notifier
from pro_service.bot.screens import community
from pro_service.bot.states import WriteReview
from pro_service.bot.ui import UI, kb
from pro_service.db.models import User
from pro_service.services.registry import Services

router = Router(name="reviews")


@router.callback_query(Rev.filter(F.a == "svc"))
async def services_list(
    query: CallbackQuery, ui: UI, services: Services, user: User, state: FSMContext
) -> None:
    await query.answer()
    await state.set_state(None)
    assert query.bot is not None
    screen = await build_reviews(ui, user, services, query.bot)
    await present(query, screen, services=services, user_id=user.id)


@router.callback_query(Rev.filter(F.a == "ls"))
async def review_list(
    query: CallbackQuery, callback_data: Rev, ui: UI, services: Services, user: User
) -> None:
    await query.answer()
    page = await services.reviews.approved(service=callback_data.svc, page=callback_data.page)
    ratings = await services.reviews.service_ratings([callback_data.svc])
    screen = community.review_list(ui, callback_data.svc, ratings[0] if ratings else None, page)
    await present(query, screen, services=services, user_id=user.id)


@router.callback_query(Rev.filter(F.a == "w"))
async def pick_order(query: CallbackQuery, ui: UI, services: Services, user: User) -> None:
    await query.answer()
    orders = list(await services.reviews.reviewable_orders(user.id))
    await present(
        query, community.reviewable_orders(ui, orders), services=services, user_id=user.id
    )


@router.callback_query(Rev.filter(F.a == "o"))
async def rate(
    query: CallbackQuery, callback_data: Rev, ui: UI, services: Services, user: User
) -> None:
    if not await services.reviews.can_review(user.id, callback_data.order):
        await query.answer(ui.t("errors.review_exists"), show_alert=True)
        return
    await query.answer()
    order = await services.checkout.get_order(callback_data.order, user.id)
    await present(query, community.rate_prompt(ui, order), services=services, user_id=user.id)


@router.callback_query(Rev.filter(F.a == "st"))
async def ask_text(
    query: CallbackQuery,
    callback_data: Rev,
    ui: UI,
    services: Services,
    user: User,
    state: FSMContext,
) -> None:
    await query.answer()
    await state.set_state(WriteReview.text)
    await state.update_data(order_id=callback_data.order, stars=callback_data.stars)
    screen = community.review_text_prompt(ui, callback_data.order, callback_data.stars)
    await present(query, screen, services=services, user_id=user.id)


async def _submit(
    event: Message | CallbackQuery,
    *,
    order_id: int,
    stars: int,
    text: str | None,
    ui: UI,
    services: Services,
    user: User,
    notifier: Notifier,
    state: FSMContext,
) -> None:
    review = await services.reviews.create(user.id, order_id, stars, text)
    await state.set_state(None)
    order = await services.checkout.get_order(order_id, user.id)
    screen = (ui.t("reviews.thanks"), kb([[ui.home()]]))
    await present(event, screen, services=services, user_id=user.id)
    await notifier.on_review(review, user, order.product_name)


@router.callback_query(Rev.filter(F.a == "sk"))
async def skip_text(
    query: CallbackQuery,
    callback_data: Rev,
    ui: UI,
    services: Services,
    user: User,
    notifier: Notifier,
    state: FSMContext,
) -> None:
    await query.answer()
    await _submit(
        query,
        order_id=callback_data.order,
        stars=callback_data.stars,
        text=None,
        ui=ui,
        services=services,
        user=user,
        notifier=notifier,
        state=state,
    )


@router.message(WriteReview.text, F.text)
async def review_text(
    message: Message, ui: UI, services: Services, user: User, notifier: Notifier, state: FSMContext
) -> None:
    data = await state.get_data()
    await _submit(
        message,
        order_id=int(data["order_id"]),
        stars=int(data["stars"]),
        text=message.text,
        ui=ui,
        services=services,
        user=user,
        notifier=notifier,
        state=state,
    )
