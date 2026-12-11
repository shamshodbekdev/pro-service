"""Admins in the bot: approve or reject payment receipts, fix stuck deliveries.

Every button edits only the message it sits on. The decision itself is taken by
``CheckoutService`` under a row lock: if another admin was faster, the button answers
with who handled it and the message is updated to show the result.
"""

from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from pro_service.bot.callbacks import Ful, Rcp
from pro_service.bot.notifier import REJECT_REASONS, Notifier
from pro_service.bot.routers.admin.support import IsAdmin
from pro_service.bot.states import ManualDelivery, ReviewReason
from pro_service.bot.ui import UI, kb
from pro_service.core.exceptions import AppError
from pro_service.db.models import User
from pro_service.domain.enums import AdminRole
from pro_service.services.checkout import ReviewResult
from pro_service.services.registry import Services

router = Router(name="admin-payments")
ADMIN = IsAdmin(AdminRole.ADMIN)


async def _after_review(
    query: CallbackQuery | None, result: ReviewResult, ui: UI, notifier: Notifier
) -> None:
    if not result.handled and query is not None:
        name = await notifier.admin_name(result.reviewer_id)
        await query.answer(
            ui.t(
                "admin.receipt_already",
                admin=name,
                status=ui.t(f"order.status.{result.order.status.value}"),
            ),
            show_alert=True,
        )
    await notifier.on_receipt_reviewed(result)


@router.callback_query(Rcp.filter(F.a == "ok"), ADMIN)
async def approve(
    query: CallbackQuery,
    callback_data: Rcp,
    ui: UI,
    user: User,
    services: Services,
    notifier: Notifier,
) -> None:
    await query.answer(ui.t("common.processing"))
    result = await services.checkout.approve(callback_data.id, admin_id=user.id)
    await _after_review(query, result, ui, notifier)


@router.callback_query(Rcp.filter(F.a == "no"), ADMIN)
async def choose_reason(
    query: CallbackQuery, callback_data: Rcp, ui: UI, notifier: Notifier
) -> None:
    await query.answer()
    if isinstance(query.message, Message):
        await query.message.edit_reply_markup(
            reply_markup=notifier.reason_markup(ui, callback_data.id)
        )


@router.callback_query(Rcp.filter(F.a == "bk"), ADMIN)
async def back_to_review(
    query: CallbackQuery, callback_data: Rcp, ui: UI, notifier: Notifier, state: FSMContext
) -> None:
    await query.answer()
    await state.set_state(None)
    if isinstance(query.message, Message):
        await query.message.edit_reply_markup(
            reply_markup=notifier.review_markup(ui, callback_data.id)
        )


@router.callback_query(Rcp.filter(F.a == "r"), ADMIN)
async def reject_with_reason(
    query: CallbackQuery,
    callback_data: Rcp,
    ui: UI,
    user: User,
    services: Services,
    notifier: Notifier,
) -> None:
    key = REJECT_REASONS[callback_data.n % len(REJECT_REASONS)]
    # The reason is stored in the customer's language, so the message they get reads well.
    order = await services.admin.order_brief(callback_data.id)
    customer_ui = await notifier.ui.for_user(order.user_id)
    reason = customer_ui.t(f"admin.reject_reason.{key}")
    await query.answer(ui.t("common.processing"))
    result = await services.checkout.reject(callback_data.id, reason, admin_id=user.id)
    await _after_review(query, result, ui, notifier)


@router.callback_query(Rcp.filter(F.a == "c"), ADMIN)
async def ask_custom_reason(
    query: CallbackQuery, callback_data: Rcp, ui: UI, state: FSMContext
) -> None:
    await query.answer()
    await state.set_state(ReviewReason.text)
    await state.update_data(order_id=callback_data.id)
    assert query.bot is not None
    await query.bot.send_message(
        query.from_user.id,
        ui.t("admin.reject_prompt"),
        reply_markup=kb(
            [[ui.btn(ui.t("common.cancel"), Rcp(id=callback_data.id, a="bk"), style="danger")]]
        ),
    )


@router.message(ReviewReason.text, F.text, ADMIN)
async def reject_custom(
    message: Message, ui: UI, user: User, services: Services, notifier: Notifier, state: FSMContext
) -> None:
    data = await state.get_data()
    await state.set_state(None)
    result = await services.checkout.reject(
        int(data["order_id"]), message.text or "", admin_id=user.id
    )
    if not result.handled:
        name = await notifier.admin_name(result.reviewer_id)
        await message.answer(
            ui.t(
                "admin.receipt_already",
                admin=name,
                status=ui.t(f"order.status.{result.order.status.value}"),
            )
        )
    else:
        await message.answer(ui.t("admin.receipt_rejected_ok", order_id=result.order.public_id))
    await notifier.on_receipt_reviewed(result)


# ---------------------------------------------------------------- stuck deliveries


@router.callback_query(Ful.filter(F.a.in_({"rt", "rf"})), ADMIN)
async def retry(
    query: CallbackQuery, callback_data: Ful, ui: UI, user: User, services: Services
) -> None:
    await query.answer(ui.t("common.processing"))
    try:
        order = await services.fulfillment.retry(
            callback_data.id, admin_id=user.id, force=callback_data.a == "rf"
        )
    except AppError as exc:
        if exc.code == "purchase_uncertain" and isinstance(query.message, Message):
            # Bitrefill may already have this purchase: ask for an explicit second click.
            await query.message.edit_reply_markup(
                reply_markup=kb(
                    [
                        [
                            ui.btn(
                                ui.t("admin.retry_force_btn"),
                                Ful(id=callback_data.id, a="rf"),
                                style="danger",
                            )
                        ],
                        [ui.back(Ful(id=callback_data.id, a="bk"))],
                    ]
                )
            )
            assert query.bot is not None
            await query.bot.send_message(query.from_user.id, ui.t("admin.purchase_uncertain"))
            return
        assert query.bot is not None
        await query.bot.send_message(query.from_user.id, ui.t(f"errors.{exc.code}", **exc.params))
        return
    if isinstance(query.message, Message):
        await query.message.edit_reply_markup(reply_markup=None)
    assert query.bot is not None
    await query.bot.send_message(
        query.from_user.id,
        ui.t(
            "admin.retry_result",
            order_id=order.public_id,
            status=ui.t(f"order.status.{order.status.value}"),
        ),
    )


@router.callback_query(Ful.filter(F.a == "bk"), ADMIN)
async def fulfil_back(query: CallbackQuery, callback_data: Ful, ui: UI) -> None:
    await query.answer()
    if isinstance(query.message, Message):
        await query.message.edit_reply_markup(reply_markup=_attention_markup(ui, callback_data.id))


def _attention_markup(ui: UI, order_id: int) -> InlineKeyboardMarkup:
    return kb(
        [
            [ui.btn(ui.t("admin.retry_btn"), Ful(id=order_id, a="rt"), style="primary")],
            [
                ui.btn(
                    ui.t("admin.deliver_btn"),
                    Ful(id=order_id, a="dm"),
                    icon="status.gift",
                    style="success",
                ),
                ui.btn(ui.t("admin.refund_btn"), Ful(id=order_id, a="rd"), style="danger"),
            ],
        ]
    )


@router.callback_query(Ful.filter(F.a == "dm"), ADMIN)
async def ask_delivery(query: CallbackQuery, callback_data: Ful, ui: UI, state: FSMContext) -> None:
    await query.answer()
    await state.set_state(ManualDelivery.text)
    await state.update_data(order_id=callback_data.id)
    assert query.bot is not None
    await query.bot.send_message(query.from_user.id, ui.t("admin.deliver_prompt"))


@router.message(ManualDelivery.text, F.text, ADMIN)
async def deliver_manually(
    message: Message, ui: UI, user: User, services: Services, state: FSMContext
) -> None:
    data = await state.get_data()
    await state.set_state(None)
    order = await services.fulfillment.deliver_manually(
        int(data["order_id"]), message.text or "", admin_id=user.id
    )
    await message.answer(ui.t("admin.delivered_ok", order_id=order.public_id))


@router.callback_query(Ful.filter(F.a == "rd"), ADMIN)
async def confirm_refund(query: CallbackQuery, callback_data: Ful, ui: UI) -> None:
    await query.answer()
    if isinstance(query.message, Message):
        await query.message.edit_reply_markup(
            reply_markup=kb(
                [
                    [
                        ui.btn(
                            ui.t("admin.refund_confirm_btn"),
                            Ful(id=callback_data.id, a="ry"),
                            style="danger",
                        )
                    ],
                    [ui.back(Ful(id=callback_data.id, a="bk"))],
                ]
            )
        )


@router.callback_query(Ful.filter(F.a == "ry"), ADMIN)
async def refund(
    query: CallbackQuery, callback_data: Ful, ui: UI, user: User, services: Services
) -> None:
    order = await services.fulfillment.refund(callback_data.id, admin_id=user.id, note=None)
    await query.answer(ui.t("admin.refunded_ok", order_id=order.public_id), show_alert=True)
    if isinstance(query.message, Message):
        await query.message.edit_reply_markup(reply_markup=None)
