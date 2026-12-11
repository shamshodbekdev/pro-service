"""Bitrefill delivery: buy the linked product from our Bitrefill balance (ADR-0016).

Exactly one purchase per order:

1. A ``bitrefill_purchases`` row is written and committed **before** ``POST /invoices``
   (status ``creating``). A crash during the call leaves that row behind, so the
   purchase is treated as *uncertain* and is never repeated automatically.
2. The answer (invoice id, status, encrypted raw JSON) is stored at once.
3. The invoice is polled (``GET /invoices/{id}``) until it is final; then every order of
   the invoice is read (``GET /orders/{id}``) for its ``redemption_info``.

Before a **new** purchase the live product is read again: if Bitrefill no longer sells
it, if its price rose more than the configured tolerance since the order was created, or
if the balance does not cover it, nothing is bought and the order needs attention (an
admin can still force the purchase).

A retry first looks at what already exists: with an invoice id it only polls; it buys
again only when the previous attempt certainly bought nothing (``failed``) or an admin
confirmed that after checking the Bitrefill dashboard (``force``).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from pro_service.bitrefill.client import (
    DELIVERED_ORDER_STATES,
    FAILED_INVOICE_STATES,
    FAILED_ORDER_STATES,
    BitrefillClient,
    BitrefillError,
    InvoiceInfo,
    Redemption,
)
from pro_service.bitrefill.keys import BitrefillKeys
from pro_service.core.logging import get_logger
from pro_service.core.security import SecretBox
from pro_service.db.base import utcnow
from pro_service.db.models import BitrefillPurchase, Order
from pro_service.db.uow import UnitOfWork, UowFactory
from pro_service.delivery.base import Delivery
from pro_service.domain.enums import DeliveryType, PurchaseStatus
from pro_service.services.pricing import dec
from pro_service.services.provider_sync import GONE_CODES, link_state
from pro_service.services.settings import SettingsService

log = get_logger(__name__)

# Polling: GET /invoices/{id} allows 60 calls per 10 minutes for the whole account.
POLL_DELAYS = (5, 10, 20, 30, 60, 120)
MAX_POLLS = 40  # about an hour and a quarter, then an admin is asked to look


@dataclass(frozen=True, slots=True)
class PurchaseResult:
    """What happened to the purchase. ``state``:

    * ``delivered``: ``text`` holds the redemption details for the customer
    * ``waiting``: Bitrefill is still working; poll again later
    * ``failed``: nothing was bought (or Bitrefill refunded it); ``reason`` says why
    * ``uncertain``: something may have been bought; an admin must check first
    * ``skipped``: nothing to do (already finished, or not a Bitrefill order)
    """

    state: str
    reason: str | None = None
    detail: str | None = None
    text: str | None = None


def poll_delay(polls: int) -> timedelta:
    return timedelta(seconds=POLL_DELAYS[min(polls, len(POLL_DELAYS) - 1)])


def format_redemption(items: list[tuple[str, Redemption]]) -> str:
    """Plain text for the customer (the bot escapes it, the Mini App shows it as is)."""
    blocks: list[str] = []
    for name, r in items:
        lines: list[str] = []
        if len(items) > 1 and name:
            lines.append(name)
        if r.code:
            lines.append(r.code)
        if r.pin:
            lines.append(f"PIN: {r.pin}")
        if r.link:
            lines.append(r.link)
        for key, value in r.extra.items():
            lines.append(f"{key}: {value}")
        if r.instructions:
            lines.append(r.instructions)
        if r.expiration_date:
            lines.append(f"⏳ {r.expiration_date}")
        blocks.append("\n".join(lines))
    return "\n\n".join(b for b in blocks if b)


class BitrefillDeliveryProvider:
    kind = DeliveryType.BITREFILL

    def __init__(
        self,
        uow: UowFactory,
        keys: BitrefillKeys,
        box: SecretBox,
        *,
        runtime: SettingsService | None = None,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._uow = uow
        self._keys = keys
        self._box = box
        self._runtime = runtime
        self._clock = clock

    async def deliver(self, uow: UnitOfWork, order: Order) -> Delivery | None:
        """Never inside the payment transaction: :meth:`purchase` runs after the commit."""
        return None

    # ------------------------------------------------------------------ helpers

    def _remember(self, purchase: BitrefillPurchase, key: str, value: Any) -> None:
        raw: dict[str, Any] = {}
        if purchase.raw_enc:
            raw = json.loads(self._box.decrypt(purchase.raw_enc))
        raw[key] = value
        purchase.raw_enc = self._box.encrypt(json.dumps(raw, default=str))

    async def _client(self) -> BitrefillClient | None:
        return await self._keys.client()

    # ------------------------------------------------------------------ purchase

    async def precheck(self, order_id: int) -> PurchaseResult | None:
        """A reason not to buy now (``failed``, nothing bought), or ``None`` to go ahead."""
        async with self._uow() as uow:
            order = await uow.orders.get(order_id)
            if order is None:
                return None
            purchase = await uow.purchases.for_order(order_id)
            if purchase is not None and (
                purchase.invoice_id
                or purchase.status in (PurchaseStatus.CREATING, PurchaseStatus.UNCERTAIN)
            ):
                return None  # an earlier attempt exists: purchase() decides what is safe
            product = await uow.products.get(order.product_id)
        if product is None or not product.bitrefill_product_id:
            return None
        client = await self._client()
        if client is None:
            return None
        tolerance = 5.0
        if self._runtime is not None:
            tolerance = (await self._runtime.get()).cost_tolerance_percent
        try:
            async with client:
                info = await client.product(product.bitrefill_product_id)
                state = link_state(product, info)
                if not state.available:
                    return PurchaseResult("failed", "unavailable_product", state.error)
                ordered = dec(order.cost_amount)
                if (
                    ordered is not None
                    and state.cost is not None
                    and state.cost > ordered * (1 + Decimal(str(tolerance)) / 100)
                ):
                    currency = order.cost_currency or ""
                    return PurchaseResult(
                        "failed", "cost_increased", f"{ordered} → {state.cost} {currency}".strip()
                    )
                need = state.cost if state.cost is not None else ordered
                balance = await client.balance()
                if need is not None and balance.amount < need:
                    return PurchaseResult(
                        "failed", "balance_too_low", f"{balance.amount} {balance.currency}"
                    )
        except BitrefillError as exc:
            if exc.code in GONE_CODES:
                return PurchaseResult("failed", "unavailable_product", exc.message)
            log.warning("bitrefill.precheck_failed", order_id=order_id, code=exc.code)
            return None  # cannot check right now; the purchase handles errors itself
        return None

    async def purchase(self, order_id: int, *, force: bool = False) -> PurchaseResult:
        """Buy the order's product once. Safe to call again: it checks state first.

        ``force`` (an admin's explicit decision) skips the price/balance check and allows
        buying again after an uncertain attempt.
        """
        if not force:
            blocked = await self.precheck(order_id)
            if blocked is not None:
                log.info("bitrefill.purchase_blocked", order_id=order_id, reason=blocked.reason)
                return blocked
        now = self._clock()
        async with self._uow() as uow:
            order = await uow.orders.lock(order_id)
            if order is None:
                return PurchaseResult("skipped")
            product = await uow.products.get(order.product_id)
            assert product is not None
            purchase = await uow.purchases.for_order(order.id, lock=True)
            recheck = False
            if purchase is not None and purchase.invoice_id:
                # Already bought (or at least invoiced): never buy again, just look.
                if purchase.status is PurchaseStatus.COMPLETE:
                    return PurchaseResult("skipped")
                purchase.status = PurchaseStatus.PENDING
                purchase.next_poll_at = now
                recheck = True
            elif (
                purchase is not None
                and purchase.status in (PurchaseStatus.CREATING, PurchaseStatus.UNCERTAIN)
                and not force
            ):
                purchase.status = PurchaseStatus.UNCERTAIN
                await uow.commit()
                return PurchaseResult("uncertain", "uncertain", purchase.last_error)
            elif not product.bitrefill_product_id or not (
                product.bitrefill_package_id or product.bitrefill_value
            ):
                return PurchaseResult("failed", "not_linked")
            else:
                if purchase is None:
                    purchase = BitrefillPurchase(
                        order_id=order.id,
                        product_id="",
                        status=PurchaseStatus.CREATING,
                        attempts=0,
                        polls=0,
                    )
                    uow.purchases.add(purchase)
                purchase.product_id = product.bitrefill_product_id or ""
                purchase.package_id = product.bitrefill_package_id
                purchase.value = None if product.bitrefill_package_id else product.bitrefill_value
                purchase.status = PurchaseStatus.CREATING
                purchase.attempts += 1
                purchase.last_error = None
            # Committed before the call: if we crash mid-call the row says "creating".
            await uow.commit()
            product_id, package_id, value = (
                purchase.product_id,
                purchase.package_id,
                purchase.value,
            )
        if recheck:
            return await self.check(order_id)

        client = await self._client()
        if client is None:
            await self._finish(order_id, PurchaseStatus.FAILED, error="no_api_key")
            return PurchaseResult("failed", "no_api_key")
        try:
            async with client:
                invoice = await client.create_invoice(
                    product_id, package_id=package_id, value=value
                )
        except BitrefillError as exc:
            state = PurchaseStatus.UNCERTAIN if exc.code == "uncertain" else PurchaseStatus.FAILED
            await self._finish(order_id, state, error=str(exc))
            log.warning("bitrefill.purchase_failed", order_id=order_id, code=exc.code)
            return PurchaseResult(
                "uncertain" if state is PurchaseStatus.UNCERTAIN else "failed",
                exc.code,
                exc.message,
            )
        except Exception as exc:  # an unexpected bug after sending: do not risk a re-buy
            await self._finish(order_id, PurchaseStatus.UNCERTAIN, error=repr(exc)[:300])
            log.exception("bitrefill.purchase_crashed", order_id=order_id)
            return PurchaseResult("uncertain", "uncertain", type(exc).__name__)

        async with self._uow() as uow:
            purchase = await uow.purchases.for_order(order_id, lock=True)
            assert purchase is not None
            purchase.invoice_id = invoice.id or None
            purchase.invoice_status = invoice.status
            purchase.bitrefill_order_ids = invoice.order_ids
            purchase.status = PurchaseStatus.PENDING
            purchase.next_poll_at = self._clock() + poll_delay(0)
            self._remember(purchase, "invoice_created", invoice.raw)
            await uow.commit()
        log.info("bitrefill.invoice_created", order_id=order_id, status=invoice.status)
        if not invoice.id:
            await self._finish(order_id, PurchaseStatus.UNCERTAIN, error="no invoice id")
            return PurchaseResult("uncertain", "uncertain", "no invoice id in the answer")
        return await self._evaluate(order_id, invoice, client=None)

    async def _finish(
        self, order_id: int, status: PurchaseStatus, *, error: str | None = None
    ) -> None:
        async with self._uow() as uow:
            purchase = await uow.purchases.for_order(order_id, lock=True)
            if purchase is None:
                return
            purchase.status = status
            purchase.last_error = error
            purchase.next_poll_at = None
            if status is PurchaseStatus.COMPLETE:
                purchase.completed_at = self._clock()
            await uow.commit()

    # ------------------------------------------------------------------ polling

    async def check(self, order_id: int) -> PurchaseResult:
        """One look at the invoice; schedules the next look while Bitrefill is working."""
        async with self._uow() as uow:
            purchase = await uow.purchases.for_order(order_id)
            if purchase is None or not purchase.invoice_id:
                return PurchaseResult("skipped")
            if purchase.status is PurchaseStatus.COMPLETE:
                return PurchaseResult("skipped")
            invoice_id = purchase.invoice_id
        client = await self._client()
        if client is None:
            return PurchaseResult("waiting", "no_api_key")
        try:
            async with client:
                invoice = await client.invoice(invoice_id)
                return await self._evaluate(order_id, invoice, client=client)
        except BitrefillError as exc:
            log.warning("bitrefill.poll_failed", order_id=order_id, code=exc.code)
            return await self._reschedule(order_id, invoice_status=None, error=str(exc))

    async def _reschedule(
        self, order_id: int, *, invoice_status: str | None, error: str | None = None
    ) -> PurchaseResult:
        async with self._uow() as uow:
            purchase = await uow.purchases.for_order(order_id, lock=True)
            if purchase is None or purchase.status is PurchaseStatus.COMPLETE:
                return PurchaseResult("skipped")
            purchase.polls += 1
            if invoice_status:
                purchase.invoice_status = invoice_status
            if error:
                purchase.last_error = error
            if purchase.polls >= MAX_POLLS:
                # Bought (there is an invoice) but not delivered in time: a person looks.
                purchase.next_poll_at = None
                await uow.commit()
                return PurchaseResult("uncertain", "delivery_timeout", purchase.invoice_status)
            purchase.next_poll_at = self._clock() + poll_delay(purchase.polls)
            await uow.commit()
        return PurchaseResult("waiting")

    async def _evaluate(
        self, order_id: int, invoice: InvoiceInfo, *, client: BitrefillClient | None
    ) -> PurchaseResult:
        if invoice.status in FAILED_INVOICE_STATES:
            await self._remember_and(order_id, "invoice_final", invoice.raw)
            await self._finish(order_id, PurchaseStatus.FAILED, error=f"invoice {invoice.status}")
            return PurchaseResult("failed", "bitrefill_failed", invoice.status)
        if invoice.status != "complete":
            return await self._reschedule(order_id, invoice_status=invoice.status)

        own_client = client is None
        if own_client:
            client = await self._client()
            if client is None:
                return await self._reschedule(order_id, invoice_status=invoice.status)
        assert client is not None
        try:
            items: list[tuple[str, Redemption]] = []
            raw_orders: list[dict[str, Any]] = []
            for oid in invoice.order_ids:
                info = await client.order(oid)
                raw_orders.append(info.raw)
                if info.status in FAILED_ORDER_STATES:
                    await self._remember_and(order_id, "orders", raw_orders)
                    await self._finish(
                        order_id, PurchaseStatus.FAILED, error=f"order {info.status}"
                    )
                    return PurchaseResult("failed", "unavailable_product", info.status)
                if info.status not in DELIVERED_ORDER_STATES:
                    return await self._reschedule(order_id, invoice_status=invoice.status)
                items.append((info.product_name, info.redemption))
        except BitrefillError as exc:
            return await self._reschedule(order_id, invoice_status=invoice.status, error=str(exc))
        finally:
            if own_client:
                await client.aclose()

        await self._remember_and(order_id, "orders", raw_orders)
        text = format_redemption(items)
        if not items or not text:
            # Paid and complete, but nothing to show: never buy again; a person delivers.
            await self._finish(order_id, PurchaseStatus.COMPLETE, error="no redemption info")
            return PurchaseResult("uncertain", "redemption_missing", invoice.status)
        await self._finish(order_id, PurchaseStatus.COMPLETE)
        return PurchaseResult("delivered", text=text)

    async def _remember_and(self, order_id: int, key: str, value: Any) -> None:
        async with self._uow() as uow:
            purchase = await uow.purchases.for_order(order_id, lock=True)
            if purchase is not None:
                self._remember(purchase, key, value)
                await uow.commit()
