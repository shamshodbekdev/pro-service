"""Admin API: HUMO automatic payments (ADR-0018).

Account wizard, listener status and control: ``super_admin``. Transactions, the
unmatched queue and attaching a transfer to an order: ``admin`` (they also get the
unmatched alerts in the bot). Secrets (api_hash, session, login code, password) are
never returned, logged or written to the audit log.
"""

from __future__ import annotations

import csv
import io
import time
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, Field

from pro_service.api.deps import AdminDep, ServicesDep, SuperAdminDep, rate_limit
from pro_service.api.schemas import Model, PageOut
from pro_service.db.models import HumoTransaction
from pro_service.domain.enums import HumoTxStatus, OrderStatus
from pro_service.humo.login import LoginStep
from pro_service.services.humo import to_tiyin

router = APIRouter(prefix="/v1/admin/humo", tags=["admin-humo"])


class HealthOut(Model):
    state: str  # connected | connecting | disconnected | error | not_configured | down | unknown
    up: bool
    account: str
    error: str
    cards: int
    started_at: datetime | None
    last_beat_at: datetime | None
    last_tx_at: datetime | None


class HumoStatusOut(Model):
    connected: bool
    account_name: str
    phone_masked: str
    connected_at: datetime | None
    health: HealthOut
    login_step: str | None  # code | password while a login is in progress
    auto_cards: int
    unmatched: int
    last_tx_at: datetime | None
    effective_flow: Literal["auto", "receipt", "blocked"]


def _ts(value: float | None) -> datetime | None:
    return datetime.fromtimestamp(value, tz=UTC) if value else None


async def _status(services: Any, admin_id: int) -> HumoStatusOut:
    info = await services.humo_accounts.info()
    health = await services.humo_board.read()
    settings = await services.container.runtime.get()
    cards = await services.humo.watched_cards()
    try:
        flow = (await services.checkout.flow_for_new_order(settings)).value
    except Exception:
        flow = "blocked"
    return HumoStatusOut(
        connected=info.connected,
        account_name=info.account_name,
        phone_masked=info.phone_masked,
        connected_at=info.connected_at,
        health=HealthOut(
            state=health.effective_state,
            up=health.up(),
            account=health.account,
            error=health.error,
            cards=health.cards,
            started_at=_ts(health.started),
            last_beat_at=_ts(health.beat),
            last_tx_at=_ts(health.last_tx),
        ),
        login_step=await services.humo_login.pending_step(admin_id),
        auto_cards=len(cards),
        unmatched=await services.humo.unmatched_count(),
        last_tx_at=await services.humo.last_at(),
        effective_flow=flow,
    )


@router.get("", response_model=HumoStatusOut)
async def status(principal: SuperAdminDep, services: ServicesDep) -> HumoStatusOut:
    return await _status(services, principal.id)


# --------------------------------------------------------------------------- wizard


class LoginStartIn(BaseModel):
    api_id: int = Field(gt=0, lt=10**10)
    api_hash: str = Field(min_length=32, max_length=32)
    phone: str = Field(min_length=7, max_length=24)


class LoginCodeIn(BaseModel):
    code: str = Field(min_length=4, max_length=12)


class LoginPasswordIn(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class LoginStepOut(Model):
    step: str
    account_name: str = ""
    bot_dialog: bool | None = None
    code_via: str = ""


def _step(step: LoginStep) -> LoginStepOut:
    return LoginStepOut(
        step=step.step,
        account_name=step.account_name,
        bot_dialog=step.bot_dialog,
        code_via=step.code_via,
    )


@router.post("/login/start", response_model=LoginStepOut)
async def login_start(
    body: LoginStartIn, principal: SuperAdminDep, services: ServicesDep
) -> LoginStepOut:
    await rate_limit(services, f"humo-login:{principal.id}", limit=5, window=3600)
    step = await services.humo_login.start(
        body.api_id, body.api_hash, body.phone, admin_id=principal.id
    )
    return _step(step)


@router.post("/login/code", response_model=LoginStepOut)
async def login_code(
    body: LoginCodeIn, principal: SuperAdminDep, services: ServicesDep
) -> LoginStepOut:
    await rate_limit(services, f"humo-code:{principal.id}", limit=10, window=600)
    return _step(await services.humo_login.submit_code(body.code, admin_id=principal.id))


@router.post("/login/password", response_model=LoginStepOut)
async def login_password(
    body: LoginPasswordIn, principal: SuperAdminDep, services: ServicesDep
) -> LoginStepOut:
    await rate_limit(services, f"humo-pass:{principal.id}", limit=10, window=600)
    return _step(await services.humo_login.submit_password(body.password, admin_id=principal.id))


@router.post("/login/cancel", status_code=204)
async def login_cancel(principal: SuperAdminDep, services: ServicesDep) -> None:
    await services.humo_login.cancel()


@router.post("/restart", response_model=HumoStatusOut)
async def restart(principal: SuperAdminDep, services: ServicesDep) -> HumoStatusOut:
    await services.humo_board.command("restart")
    async with services.container.uow() as uow:
        uow.audit.record(principal.id, "humo.restart", "humo", None, {})
        await uow.commit()
    return await _status(services, principal.id)


@router.post("/disconnect", response_model=HumoStatusOut)
async def disconnect(principal: SuperAdminDep, services: ServicesDep) -> HumoStatusOut:
    """Log the account out of Telegram and wipe the stored session."""
    await services.humo_login.disconnect(admin_id=principal.id)
    return await _status(services, principal.id)


class BotCheckOut(Model):
    reachable: bool
    has_dialog: bool
    last_message_at: datetime | None
    error: str | None
    bot_username: str


@router.get("/check-bot", response_model=BotCheckOut)
async def check_bot(principal: SuperAdminDep, services: ServicesDep) -> BotCheckOut:
    await rate_limit(services, "humo-check-bot", limit=10, window=600)
    result = await services.humo_login.check_bot()
    settings = await services.container.runtime.get()
    return BotCheckOut(
        reachable=result.reachable,
        has_dialog=result.has_dialog,
        last_message_at=result.last_message_at,
        error=result.error,
        bot_username=settings.humo_bot_username,
    )


# --------------------------------------------------------------------------- transfers


class TxOut(Model):
    id: int
    amount: int
    currency: str
    card_last4: str
    card_id: int | None
    description: str | None
    performed_at: datetime | None
    received_at: datetime
    status: HumoTxStatus
    reason: str | None
    order_id: int | None
    order_public_id: str | None
    suggested_order_id: int | None
    handled_by: int | None
    handled_at: datetime | None
    note: str | None


def tx_out(t: HumoTransaction) -> TxOut:
    return TxOut(
        id=t.id,
        amount=t.amount_tiyin,
        currency=t.currency,
        card_last4=t.card_last4,
        card_id=t.card_id,
        description=t.description,
        performed_at=t.performed_at,
        received_at=t.created_at,
        status=t.status,
        reason=t.reason,
        order_id=t.order_id,
        order_public_id=f"BOT-{t.order_id}" if t.order_id else None,
        suggested_order_id=t.suggested_order_id,
        handled_by=t.handled_by,
        handled_at=t.handled_at,
        note=t.note,
    )


TxFilter = Literal["all", "unmatched", "matched", "dismissed"]
FILTERS: dict[str, tuple[HumoTxStatus, ...] | None] = {
    "all": None,
    "unmatched": (HumoTxStatus.UNMATCHED, HumoTxStatus.NEW),
    "matched": (HumoTxStatus.MATCHED, HumoTxStatus.ATTACHED),
    "dismissed": (HumoTxStatus.IGNORED, HumoTxStatus.REFUNDED),
}


@router.get("/transactions", response_model=PageOut[TxOut])
async def transactions(
    principal: AdminDep,
    services: ServicesDep,
    status: TxFilter = "all",
    q: str | None = Query(default=None, max_length=32),
    since: datetime | None = None,
    until: datetime | None = None,
    page: int = Query(default=1, ge=1),
) -> PageOut[TxOut]:
    per_page = 30
    rows, total = await services.humo.search(
        statuses=FILTERS[status], q=q, since=since, until=until, page=page, per_page=per_page
    )
    return PageOut[TxOut](
        items=[tx_out(t) for t in rows],
        total=total,
        page=page,
        per_page=per_page,
        pages=max(1, -(-total // per_page)),
    )


@router.get("/transactions.csv")
async def transactions_csv(
    principal: AdminDep,
    services: ServicesDep,
    status: TxFilter = "all",
    q: str | None = Query(default=None, max_length=32),
    since: datetime | None = None,
    until: datetime | None = None,
) -> Response:
    await rate_limit(services, f"humo-csv:{principal.id}", limit=10, window=600)
    rows, _ = await services.humo.search(
        statuses=FILTERS[status], q=q, since=since, until=until, page=1, per_page=10_000
    )
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        ["id", "received_at", "performed_at", "amount_uzs", "card", "status", "reason", "order"]
    )
    for t in rows:
        writer.writerow(
            [
                t.id,
                t.created_at.isoformat(),
                t.performed_at.isoformat() if t.performed_at else "",
                f"{Decimal(t.amount_tiyin) / 100:.2f}",
                f"*{t.card_last4}",
                t.status.value,
                t.reason or "",
                f"BOT-{t.order_id}" if t.order_id else "",
            ]
        )
    name = f"humo-transactions-{time.strftime('%Y%m%d-%H%M')}.csv"
    return Response(
        content=out.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Cache-Control": "no-store",
        },
    )


class AttachIn(BaseModel):
    order: str = Field(min_length=1, max_length=24)  # BOT-123 or 123


class DismissIn(BaseModel):
    status: Literal["ignored", "refunded"]
    note: str | None = Field(default=None, max_length=255)


class DecisionOut(Model):
    handled: bool
    transaction: TxOut
    order_status: OrderStatus | None = None


@router.post("/transactions/{tx_id}/attach", response_model=DecisionOut)
async def attach(
    tx_id: int, body: AttachIn, principal: AdminDep, services: ServicesDep
) -> DecisionOut:
    result = await services.humo.attach(tx_id, body.order, admin_id=principal.id)
    status = result.outcome.order.status if result.outcome else None
    return DecisionOut(handled=result.handled, transaction=tx_out(result.tx), order_status=status)


@router.post("/transactions/{tx_id}/dismiss", response_model=DecisionOut)
async def dismiss(
    tx_id: int, body: DismissIn, principal: AdminDep, services: ServicesDep
) -> DecisionOut:
    result = await services.humo.dismiss(
        tx_id, HumoTxStatus(body.status), admin_id=principal.id, note=body.note
    )
    return DecisionOut(handled=result.handled, transaction=tx_out(result.tx))


# --------------------------------------------------------------------------- test tool


class ParseIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class ParseOut(Model):
    recognised: bool
    type: str | None = None  # credit | debit | reversal | unknown
    amount: int | None = None  # tiyin
    currency: str | None = None
    card_last4: str | None = None
    performed_at: datetime | None = None
    description: str | None = None
    counts_as_payment: bool = False  # an incoming transfer on a watched card
    card_watched: bool = False
    would_match: str | None = None  # BOT-123 of the order it would pay now


@router.post("/parse", response_model=ParseOut)
async def parse(body: ParseIn, principal: SuperAdminDep, services: ServicesDep) -> ParseOut:
    """Parse a pasted notification without storing anything or touching money."""
    from humo_auto_pay import TransactionType, parse_message

    from pro_service.db.repositories.pricing import open_auto_order
    from pro_service.services.humo import local_to_utc

    parsed = parse_message(body.text)
    if parsed is None:
        return ParseOut(recognised=False)
    cards = await services.humo.watched_cards()
    card = next((c for c in cards if c.last4 == parsed.card_last4), None)
    amount = to_tiyin(parsed.amount)
    is_credit = parsed.type is TransactionType.CREDIT
    match = None
    if is_credit and card is not None and parsed.currency.upper() == "UZS":
        async with services.container.uow() as uow:
            order = await open_auto_order(uow.orders, card.id, amount)
            match = order.public_id if order else None
    return ParseOut(
        recognised=True,
        type=parsed.type.value,
        amount=amount,
        currency=parsed.currency,
        card_last4=parsed.card_last4,
        performed_at=local_to_utc(parsed.performed_at),
        description=parsed.description,
        counts_as_payment=is_credit and card is not None,
        card_watched=card is not None,
        would_match=match,
    )
