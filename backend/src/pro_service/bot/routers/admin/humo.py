"""Admins in the bot: unmatched HUMO transfers (attach to an order, refunded, ignore).

The decision is taken by ``HumoPayments`` under a row lock; a late click on another
admin's copy only says who handled it. Each button edits only its own message.
"""

from __future__ import annotations

import contextlib
from html import escape

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramNotFound
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from pro_service.bot.callbacks import Hum
from pro_service.bot.notifier import Notifier
from pro_service.bot.routers.admin.support import IsAdmin
from pro_service.bot.states import HumoAttach
from pro_service.bot.ui import UI, kb
from pro_service.core.exceptions import AppError
from pro_service.db.models import User
from pro_service.domain.enums import AdminRole, HumoTxStatus
from pro_service.services.humo import DecisionResult
from pro_service.services.registry import Services

router = Router(name="admin-humo")
ADMIN = IsAdmin(AdminRole.ADMIN)


def _result_text(ui: UI, notifier_text: str, result: DecisionResult, admin: str) -> str:
    tx = result.tx
    if tx.status in (HumoTxStatus.ATTACHED, HumoTxStatus.MATCHED) and tx.order_id:
        verdict = ui.t("admin.humo_attached", order_id=f"BOT-{tx.order_id}", admin=escape(admin))
    else:
        verdict = ui.t(f"admin.humo_done.{tx.status.value}", admin=escape(admin))
    return f"{notifier_text}\n\n{verdict}"


async def _finish(
    query: CallbackQuery | None,
    message: Message | None,
    result: DecisionResult,
    ui: UI,
    notifier: Notifier,
) -> None:
    admin = await notifier.admin_name(result.tx.handled_by)
    if not result.handled and query is not None:
        await query.answer(ui.t("admin.humo_already", admin=admin), show_alert=True)
    if message is not None:
        text = _result_text(ui, notifier.unmatched_text(ui, result.tx), result, admin)
        # An unchanged text or a deleted message needs no fixing.
        with contextlib.suppress(TelegramBadRequest, TelegramNotFound):
            await message.edit_text(text, reply_markup=None)


@router.callback_query(Hum.filter(F.a == "at"), ADMIN)
async def attach_suggested(
    query: CallbackQuery,
    callback_data: Hum,
    ui: UI,
    user: User,
    services: Services,
    notifier: Notifier,
) -> None:
    await query.answer(ui.t("common.processing"))
    message = query.message if isinstance(query.message, Message) else None
    try:
        result = await services.humo.attach(callback_data.id, callback_data.o, admin_id=user.id)
    except AppError as exc:
        assert query.bot is not None
        await query.bot.send_message(user.id, ui.t(f"errors.{exc.code}", **exc.params))
        return
    await _finish(query, message, result, ui, notifier)


@router.callback_query(Hum.filter(F.a == "ao"), ADMIN)
async def attach_other(
    query: CallbackQuery,
    callback_data: Hum,
    ui: UI,
    state: FSMContext,
) -> None:
    await query.answer()
    await state.set_state(HumoAttach.order_ref)
    message_id = query.message.message_id if isinstance(query.message, Message) else 0
    await state.update_data(tx_id=callback_data.id, message_id=message_id)
    assert query.bot is not None
    await query.bot.send_message(
        query.from_user.id,
        ui.t("admin.humo_attach_prompt"),
        reply_markup=kb([[ui.btn(ui.t("common.cancel"), Hum(id=callback_data.id, a="cx"))]]),
    )


@router.callback_query(Hum.filter(F.a == "cx"), ADMIN)
async def attach_cancel(query: CallbackQuery, ui: UI, state: FSMContext) -> None:
    await query.answer()
    await state.set_state(None)
    if isinstance(query.message, Message):
        await query.message.edit_text(ui.t("admin.humo_attach_cancelled"), reply_markup=None)


@router.message(HumoAttach.order_ref, F.text, ADMIN)
async def attach_typed(
    message: Message,
    ui: UI,
    user: User,
    services: Services,
    notifier: Notifier,
    state: FSMContext,
) -> None:
    data = await state.get_data()
    tx_id = int(data.get("tx_id", 0))
    try:
        result = await services.humo.attach(tx_id, (message.text or "").strip(), admin_id=user.id)
    except AppError as exc:
        await message.answer(ui.t(f"errors.{exc.code}", **exc.params))
        return  # stay in the state: the admin can type another id
    await state.set_state(None)
    admin = await notifier.admin_name(result.tx.handled_by)
    if not result.handled:
        await message.answer(ui.t("admin.humo_already", admin=admin))
        return
    await message.answer(
        ui.t("admin.humo_attached", order_id=f"BOT-{result.tx.order_id}", admin=escape(admin))
    )


@router.callback_query(Hum.filter(F.a.in_({"rf", "ig"})), ADMIN)
async def dismiss(
    query: CallbackQuery,
    callback_data: Hum,
    ui: UI,
    user: User,
    services: Services,
    notifier: Notifier,
) -> None:
    await query.answer(ui.t("common.processing"))
    status = HumoTxStatus.REFUNDED if callback_data.a == "rf" else HumoTxStatus.IGNORED
    result = await services.humo.dismiss(callback_data.id, status, admin_id=user.id)
    message = query.message if isinstance(query.message, Message) else None
    await _finish(query, message, result, ui, notifier)
