"""HUMO transfers → paid orders (ADR-0018).

1. The listener process calls :meth:`HumoPayments.store` for every incoming transfer the
   library reports. The row is unique per Telegram message (``dedup_key``), so a
   notification delivered twice is stored once.
2. The bot process calls :meth:`HumoPayments.process` (pub/sub, plus a sweep job). In one
   transaction it locks the transfer and the order waiting for exactly this amount on
   exactly this card, and pays it through the normal paid flow. A transfer pays at most
   one order; an order is paid at most once (the order leaves the payable states, and
   payments are unique per ``humo-<id>``).
3. Anything else becomes *unmatched* with a reason and, where possible, the order it
   probably belongs to. Admins attach it to an order (normal paid flow) or dismiss it.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from pro_service.core.exceptions import ConflictError, NotFoundError, ValidationError
from pro_service.core.logging import get_logger
from pro_service.core.security import SecretBox
from pro_service.db.base import utcnow
from pro_service.db.models import HumoTransaction, Order, PaymentCard
from pro_service.db.repositories.pricing import open_auto_order, recent_auto_orders
from pro_service.db.uow import UnitOfWork, UowFactory
from pro_service.domain.enums import PAID_STATUSES, HumoTxStatus, OrderStatus
from pro_service.domain.values import OrderId
from pro_service.humo.health import HealthBoard
from pro_service.services.settings import SettingsService

if TYPE_CHECKING:
    from humo_auto_pay import Transaction

    from pro_service.services.checkout import CheckoutService, PaymentOutcome

log = get_logger(__name__)

TASHKENT = ZoneInfo("Asia/Tashkent")
LOOKBACK = timedelta(days=7)
ATTACHABLE = (
    OrderStatus.AWAITING_PAYMENT,
    OrderStatus.PENDING_REVIEW,
    OrderStatus.REJECTED,
    OrderStatus.EXPIRED,
    OrderStatus.CANCELLED,
)
DISMISSED = (HumoTxStatus.IGNORED, HumoTxStatus.REFUNDED)


def to_tiyin(amount: Decimal) -> int:
    return int((amount * 100).to_integral_value())


def local_to_utc(value: datetime | None) -> datetime | None:
    """@HUMOcardbot prints Tashkent time without a zone."""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=TASHKENT)
    return value.astimezone(UTC)


@dataclass(frozen=True, slots=True)
class ProcessResult:
    tx: HumoTransaction
    outcome: PaymentOutcome | None = None  # matched: the paid order

    @property
    def matched(self) -> bool:
        return self.outcome is not None


@dataclass(frozen=True, slots=True)
class DecisionResult:
    tx: HumoTransaction
    handled: bool  # False: someone else decided first
    outcome: PaymentOutcome | None = None


class HumoPayments:
    def __init__(
        self,
        uow: UowFactory,
        checkout: CheckoutService,
        runtime: SettingsService,
        box: SecretBox,
        board: HealthBoard,
        *,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._uow = uow
        self._checkout = checkout
        self._runtime = runtime
        self._box = box
        self._board = board
        self._clock = clock

    # ------------------------------------------------------------------ listener side

    async def watched_cards(self) -> list[PaymentCard]:
        async with self._uow() as uow:
            return [c for c in await uow.cards.active() if c.auto_enabled]

    async def store(self, tx: Transaction, *, account_key: str) -> int | None:
        """Save a transfer reported by the library. ``None``: already stored."""
        if tx.message_id is not None:
            dedup = f"{account_key}:{tx.message_id}"
        else:  # no message id (should not happen with Telegram): hash the content
            digest = hashlib.sha256(tx.raw_text.encode()).hexdigest()[:32]
            dedup = f"{account_key}:h{digest}"
        async with self._uow() as uow:
            card = next(
                (
                    c
                    for c in await uow.cards.active()
                    if c.auto_enabled and c.last4 == tx.card_last4
                ),
                None,
            )
            tx_id = await uow.humo_tx.insert_new(
                {
                    "dedup_key": dedup[:64],
                    "message_id": tx.message_id,
                    "amount_tiyin": to_tiyin(tx.amount),
                    "currency": (tx.currency or "UZS")[:8],
                    "card_last4": tx.card_last4,
                    "card_id": card.id if card else None,
                    "description": (tx.description or "")[:128] or None,
                    "performed_at": local_to_utc(tx.performed_at),
                    "raw_enc": self._box.encrypt(tx.raw_text) if tx.raw_text else None,
                }
            )
            await uow.commit()
        if tx_id is not None:
            log.info("humo.stored", tx_id=tx_id, card=tx.card_last4)
            await self._board.announce_tx(tx_id)
        return tx_id

    # ------------------------------------------------------------------ bot side

    async def pending_ids(self) -> Sequence[int]:
        async with self._uow() as uow:
            return await uow.humo_tx.new_ids()

    async def process(self, tx_id: int) -> ProcessResult | None:
        """Match one stored transfer to its order (no-op if already processed)."""
        settings = await self._runtime.get()
        outcome: PaymentOutcome | None = None
        async with self._uow() as uow:
            tx = await uow.humo_tx.lock(tx_id)
            if tx is None or tx.status is not HumoTxStatus.NEW:
                return None
            order = None
            if tx.currency.upper() != "UZS":
                tx.reason = "currency"
            elif tx.card_id is None:
                tx.reason = "unknown_card"
            else:
                order = await open_auto_order(uow.orders, tx.card_id, tx.amount_tiyin)
            if order is not None:
                outcome = await self._checkout.confirm_transfer(
                    uow,
                    order,
                    external_id=f"humo-{tx.id}",
                    amount_tiyin=tx.amount_tiyin,
                    raw={"humo_tx": tx.id, "card": tx.card_last4, "auto": True},
                    settings=settings,
                )
                tx.status = HumoTxStatus.MATCHED
                tx.order_id = order.id
                tx.reason = None
            else:
                tx.status = HumoTxStatus.UNMATCHED
                if tx.reason is None and tx.card_id is not None:
                    tx.reason, tx.suggested_order_id = await self._explain(uow, tx)
            await uow.commit()
        if outcome is not None:
            log.info("humo.matched", tx_id=tx.id, order_id=tx.order_id)
            await self._checkout.after_payment(outcome)
        else:
            log.info("humo.unmatched", tx_id=tx.id, reason=tx.reason)
        return ProcessResult(tx, outcome)

    async def _explain(self, uow: UnitOfWork, tx: HumoTransaction) -> tuple[str, int | None]:
        """Why nothing matched, and the order this money most likely belongs to."""
        assert tx.card_id is not None
        since = self._clock() - LOOKBACK
        for order in await recent_auto_orders(uow.orders, tx.card_id, tx.amount_tiyin, since):
            if order.status in PAID_STATUSES or order.status is OrderStatus.REFUNDED:
                return "duplicate_payment", order.id
            if order.status in (OrderStatus.EXPIRED, OrderStatus.CANCELLED):
                return "late", order.id
        # Paid the price without the unique tail (or a rounded amount)?
        guess = await uow.orders.open_auto_close_to(tx.card_id, tx.amount_tiyin)
        if guess is not None:
            return "wrong_amount", guess.id
        return "no_order", None

    # ------------------------------------------------------------------ admin actions

    async def attach(self, tx_id: int, order_ref: str | int, *, admin_id: int) -> DecisionResult:
        """Pay ``order_ref`` with an unmatched transfer (normal paid flow)."""
        order_id = order_ref if isinstance(order_ref, int) else OrderId.parse(order_ref).value
        settings = await self._runtime.get()
        async with self._uow() as uow:
            tx = await uow.humo_tx.lock(tx_id)
            if tx is None:
                raise NotFoundError()
            if tx.status is not HumoTxStatus.UNMATCHED:
                return DecisionResult(tx, handled=False)
            order = await uow.orders.lock(order_id)
            if order is None:
                raise NotFoundError("order_not_found", order_id=str(OrderId(order_id)))
            if order.status not in ATTACHABLE:
                raise ConflictError("order_already_paid", order_id=order.public_id)
            outcome = await self._checkout.confirm_transfer(
                uow,
                order,
                external_id=f"humo-{tx.id}",
                amount_tiyin=tx.amount_tiyin,
                raw={
                    "humo_tx": tx.id,
                    "card": tx.card_last4,
                    "attached_by": admin_id,
                    "expected": order.amount_due,
                },
                settings=settings,
            )
            tx.status = HumoTxStatus.ATTACHED
            tx.order_id = order.id
            tx.handled_by = admin_id
            tx.handled_at = self._clock()
            uow.audit.record(
                admin_id,
                "humo.attach",
                "order",
                order.id,
                {"tx": tx.id, "amount": tx.amount_tiyin, "expected": order.amount_due},
            )
            await uow.commit()
        log.info("humo.attached", tx_id=tx_id, order_id=order_id, admin_id=admin_id)
        await self._checkout.after_payment(outcome)
        return DecisionResult(tx, handled=True, outcome=outcome)

    async def dismiss(
        self, tx_id: int, status: HumoTxStatus, *, admin_id: int, note: str | None = None
    ) -> DecisionResult:
        """Not a customer payment (ignored) or money sent back (refunded)."""
        if status not in DISMISSED:
            raise ValidationError("invalid_status")
        async with self._uow() as uow:
            tx = await uow.humo_tx.lock(tx_id)
            if tx is None:
                raise NotFoundError()
            if tx.status is not HumoTxStatus.UNMATCHED:
                return DecisionResult(tx, handled=False)
            tx.status = status
            tx.handled_by = admin_id
            tx.handled_at = self._clock()
            tx.note = (note or "").strip()[:255] or None
            uow.audit.record(admin_id, f"humo.{status.value}", "humo_tx", tx.id, {})
            await uow.commit()
        return DecisionResult(tx, handled=True)

    # ------------------------------------------------------------------ queries

    async def get(self, tx_id: int) -> HumoTransaction:
        async with self._uow() as uow:
            tx = await uow.humo_tx.get(tx_id)
        if tx is None:
            raise NotFoundError()
        return tx

    async def raw_text(self, tx: HumoTransaction) -> str:
        return self._box.decrypt(tx.raw_enc) if tx.raw_enc else ""

    async def search(
        self,
        *,
        statuses: Sequence[HumoTxStatus] | None = None,
        q: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        page: int = 1,
        per_page: int = 30,
    ) -> tuple[Sequence[HumoTransaction], int]:
        async with self._uow() as uow:
            return await uow.humo_tx.search(
                statuses=statuses,
                q=q,
                since=since,
                until=until,
                limit=per_page,
                offset=(max(page, 1) - 1) * per_page,
            )

    async def unmatched_count(self) -> int:
        async with self._uow() as uow:
            return await uow.humo_tx.count(HumoTxStatus.UNMATCHED)

    async def last_at(self) -> datetime | None:
        async with self._uow() as uow:
            return await uow.humo_tx.last_at()

    async def order_for(self, order_id: int) -> Order | None:
        async with self._uow() as uow:
            return await uow.orders.get(order_id)
