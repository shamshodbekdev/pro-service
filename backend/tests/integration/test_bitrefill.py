"""Bitrefill delivery and key management against a mocked API (respx): no real purchases."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
import respx
from sqlalchemy import select

from pro_service.core.exceptions import ConflictError, ValidationError
from pro_service.db.models import AuditLog, BitrefillPurchase, Order, Setting, Subscription
from pro_service.delivery.base import Delivery
from pro_service.domain.enums import DeliveryType, OrderStatus, PurchaseStatus
from pro_service.services.checkout import CheckoutService

from .conftest import ADMIN, BITREFILL_URL, World

pytestmark = pytest.mark.integration

KEY = "bitrefill-personal-key-0123456789abcd"
CODE = "GIFT-ABCD-EFGH-1234"


class Recorder:
    """A fulfilment listener (the bot notifier in production)."""

    def __init__(self) -> None:
        self.delivered: list[tuple[int, str]] = []
        self.attention: list[tuple[int, str, bool]] = []
        self.refunded: list[int] = []

    async def on_delivered(
        self, order: Order, delivery: Delivery, sub: Subscription | None
    ) -> None:
        self.delivered.append((order.id, delivery.credentials))

    async def on_attention(
        self, order: Order, reason: str, detail: str | None, *, first: bool
    ) -> None:
        self.attention.append((order.id, reason, first))

    async def on_refunded(self, order: Order) -> None:
        self.refunded.append(order.id)


def product_payload(*, price: float = 10.5, in_stock: bool = True) -> dict[str, Any]:
    return {
        "data": {
            "id": "steam-usa",
            "name": "Steam USA",
            "currency": "USD",
            "in_stock": in_stock,
            "packages": [{"package_id": "steam-usa<&>10", "value": "10", "price": price}],
        }
    }


@pytest.fixture
def api() -> Any:
    """Bitrefill mock. The live product and the balance (read before every purchase)
    answer by default; tests replace ``routes["product"]`` / ``routes["balance"]``."""
    with respx.mock(base_url=BITREFILL_URL, assert_all_called=False) as router:
        router.get("/products/steam-usa", name="product").respond(200, json=product_payload())
        router.get("/accounts/balance", name="balance").respond(
            200, json={"data": {"balance": 1000, "currency": "USD"}}
        )
        yield router


@pytest.fixture
async def shop(world: World) -> tuple[World, Recorder]:
    await world.keys.save(KEY, admin_id=ADMIN)
    recorder = Recorder()
    world.fulfillment.listeners.append(recorder)
    await world.user(1)
    return world, recorder


def invoice(status: str, *, order_status: str = "processing") -> dict[str, Any]:
    return {
        "data": {
            "id": "inv-1",
            "status": status,
            "orders": [{"id": "ord-1", "status": order_status}],
        }
    }


def order(status: str = "delivered", redemption: Any = None) -> dict[str, Any]:
    return {
        "data": {
            "id": "ord-1",
            "status": status,
            "product": {"name": "Steam 10 USD"},
            "redemption_info": redemption
            if redemption is not None
            else {"code": CODE, "pin": "4321", "instructions": "Redeem on store.steampowered.com"},
        }
    }


async def _bitrefill_order(world: World) -> Order:
    product = await world.product(
        stock=0, delivery=DeliveryType.BITREFILL, bitrefill="steam-usa", package="steam-usa<&>10"
    )
    return await world.checkout.create_order(1, product.id)


async def _purchase(world: World, order_id: int) -> BitrefillPurchase:
    async with world.uow() as uow:
        purchase = await uow.purchases.for_order(order_id)
    assert purchase is not None
    return purchase


async def _status(world: World, order_id: int) -> OrderStatus:
    return (await world.checkout.get_order(order_id, 1)).status


# --------------------------------------------------------------------------- delivery


async def test_purchase_completes_at_once(shop: tuple[World, Recorder], api: Any) -> None:
    world, rec = shop
    buy = api.post("/invoices").respond(200, json=invoice("complete", order_status="delivered"))
    api.get("/orders/ord-1").respond(200, json=order())
    o = await _bitrefill_order(world)
    result = await world.pay(o)
    assert result.outcome is not None and result.outcome.bitrefill
    assert result.order.status is OrderStatus.DELIVERING
    await world.fulfillment.wait_idle()

    assert buy.call_count == 1
    sent = json.loads(buy.calls[0].request.content)
    assert sent == {
        "products": [{"product_id": "steam-usa", "quantity": 1, "package_id": "steam-usa<&>10"}],
        "payment_method": "balance",
        "auto_pay": True,
    }
    assert buy.calls[0].request.headers["authorization"] == f"Bearer {KEY}"
    assert await _status(world, o.id) is OrderStatus.DELIVERED
    text = (await world.checkout.delivered(o.id, 1)).delivery.credentials
    assert CODE in text and "PIN: 4321" in text and "Redeem on" in text
    assert rec.delivered == [(o.id, text)] and rec.attention == []
    purchase = await _purchase(world, o.id)
    assert purchase.status is PurchaseStatus.COMPLETE and purchase.invoice_id == "inv-1"
    assert purchase.raw_enc is not None and CODE.encode() not in purchase.raw_enc  # encrypted
    # Stored order text is encrypted too.
    async with world.uow() as uow:
        stored = (await uow.session.execute(select(Order.delivery_enc))).scalar_one()
    assert stored is not None and CODE.encode() not in stored


async def test_async_pending_then_done_by_polling(shop: tuple[World, Recorder], api: Any) -> None:
    world, rec = shop
    api.post("/invoices").respond(200, json=invoice("payment_confirmed"))
    poll = api.get("/invoices/inv-1")
    poll.side_effect = [httpx.Response(200, json=invoice("payment_confirmed"))] * 4 + [
        httpx.Response(200, json=invoice("complete", order_status="delivered"))
    ]
    api.get("/orders/ord-1").respond(200, json=order(redemption="Code: XYZ-1"))
    o = await _bitrefill_order(world)
    await world.pay(o)
    await world.fulfillment.wait_idle()
    # The quick polls ran out: the order waits for the scheduler.
    assert await _status(world, o.id) is OrderStatus.DELIVERING
    purchase = await _purchase(world, o.id)
    assert purchase.status is PurchaseStatus.PENDING and purchase.next_poll_at is not None

    world.clock.advance(minutes=5)
    assert await world.fulfillment.poll_due() == 1
    assert await _status(world, o.id) is OrderStatus.DELIVERED
    assert rec.delivered and "XYZ-1" in rec.delivered[0][1]
    assert api.calls.call_count >= 7
    assert len([c for c in api.calls if c.request.method == "POST"]) == 1


async def test_insufficient_balance_needs_attention(shop: tuple[World, Recorder], api: Any) -> None:
    world, rec = shop
    buy = api.post("/invoices")
    buy.side_effect = [
        httpx.Response(400, json={"error_code": "balance_too_low", "message": "Balance too low"}),
        httpx.Response(200, json=invoice("complete", order_status="delivered")),
    ]
    api.get("/orders/ord-1").respond(200, json=order())
    o = await _bitrefill_order(world)
    await world.pay(o)
    await world.fulfillment.wait_idle()
    assert await _status(world, o.id) is OrderStatus.NEEDS_ATTENTION
    assert rec.attention == [(o.id, "balance_too_low", True)]
    assert (await _purchase(world, o.id)).status is PurchaseStatus.FAILED

    # Balance topped up: the admin retries; the failed attempt bought nothing, so buy again.
    order_after = await world.fulfillment.retry(o.id, admin_id=ADMIN)
    assert order_after.status is OrderStatus.DELIVERED
    assert buy.call_count == 2
    assert (await _purchase(world, o.id)).attempts == 2


async def test_unavailable_product(shop: tuple[World, Recorder], api: Any) -> None:
    world, rec = shop
    api.post("/invoices").respond(
        400, json={"error_code": "out_of_stock", "message": "Product is out of stock"}
    )
    o = await _bitrefill_order(world)
    await world.pay(o)
    await world.fulfillment.wait_idle()
    assert await _status(world, o.id) is OrderStatus.NEEDS_ATTENTION
    assert rec.attention[0][1] == "unavailable_product"


async def test_failed_bitrefill_order(shop: tuple[World, Recorder], api: Any) -> None:
    world, rec = shop
    api.post("/invoices").respond(200, json=invoice("complete", order_status="failed"))
    api.get("/orders/ord-1").respond(200, json=order("failed"))
    o = await _bitrefill_order(world)
    await world.pay(o)
    await world.fulfillment.wait_idle()
    assert rec.attention[0][1] == "unavailable_product"
    assert (await _purchase(world, o.id)).status is PurchaseStatus.FAILED


async def test_api_down_is_uncertain_and_never_rebought(
    shop: tuple[World, Recorder], api: Any
) -> None:
    world, rec = shop
    buy = api.post("/invoices").respond(502, json={"message": "Bad gateway"})
    o = await _bitrefill_order(world)
    await world.pay(o)
    await world.fulfillment.wait_idle()
    # A 5xx after sending a purchase: it may have gone through. Not repeated automatically.
    assert buy.call_count == 1
    assert rec.attention == [(o.id, "uncertain", True)]
    assert (await _purchase(world, o.id)).status is PurchaseStatus.UNCERTAIN

    with pytest.raises(ConflictError, match="purchase_uncertain"):
        await world.fulfillment.retry(o.id, admin_id=ADMIN)
    assert buy.call_count == 1

    # The admin checked Bitrefill: nothing was bought. An explicit force buys once more.
    buy.respond(200, json=invoice("complete", order_status="delivered"))
    api.get("/orders/ord-1").respond(200, json=order())
    done = await world.fulfillment.retry(o.id, admin_id=ADMIN, force=True)
    assert done.status is OrderStatus.DELIVERED
    assert buy.call_count == 2


async def test_retry_with_invoice_only_checks(shop: tuple[World, Recorder], api: Any) -> None:
    world, rec = shop
    buy = api.post("/invoices").respond(200, json=invoice("payment_confirmed"))
    poll = api.get("/invoices/inv-1").respond(200, json=invoice("payment_confirmed"))
    o = await _bitrefill_order(world)
    await world.pay(o)
    await world.fulfillment.wait_idle()
    async with world.uow() as uow:  # simulate the poll budget running out
        purchase = await uow.purchases.for_order(o.id, lock=True)
        assert purchase is not None
        purchase.polls = 39
        await uow.commit()
    world.clock.advance(minutes=5)
    await world.fulfillment.poll_due()
    assert await _status(world, o.id) is OrderStatus.NEEDS_ATTENTION
    assert rec.attention[-1][1] == "delivery_timeout"

    poll.respond(200, json=invoice("complete", order_status="delivered"))
    api.get("/orders/ord-1").respond(200, json=order())
    for force in (False, True):  # even a forced retry never buys again once invoiced
        await world.fulfillment.wait_idle()
        if await _status(world, o.id) is OrderStatus.NEEDS_ATTENTION:
            await world.fulfillment.retry(o.id, admin_id=ADMIN, force=force)
    assert await _status(world, o.id) is OrderStatus.DELIVERED
    assert buy.call_count == 1


async def test_purchase_is_idempotent(shop: tuple[World, Recorder], api: Any) -> None:
    world, _ = shop
    buy = api.post("/invoices").respond(200, json=invoice("complete", order_status="delivered"))
    api.get("/orders/ord-1").respond(200, json=order())
    o = await _bitrefill_order(world)
    await world.pay(o)
    await world.fulfillment.wait_idle()
    for _ in range(3):
        assert (await world.bitrefill.purchase(o.id)).state == "skipped"
        assert (await world.bitrefill.purchase(o.id, force=True)).state == "skipped"
    assert buy.call_count == 1


async def test_crash_mid_purchase_is_recovered_as_uncertain(
    shop: tuple[World, Recorder], api: Any
) -> None:
    world, rec = shop
    o = await _bitrefill_order(world)
    async with world.uow() as uow:  # the process died right after committing «creating»
        uow.purchases.add(
            BitrefillPurchase(order_id=o.id, product_id="steam-usa", status=PurchaseStatus.CREATING)
        )
        order_row = await uow.orders.lock(o.id)
        assert order_row is not None
        order_row.status = OrderStatus.DELIVERING
        await uow.commit()
    buy = api.post("/invoices")
    assert (await world.bitrefill.purchase(o.id)).state == "uncertain"
    assert buy.call_count == 0
    world.clock.advance(minutes=11)
    async with world.uow() as uow:
        purchase = await uow.purchases.for_order(o.id, lock=True)
        assert purchase is not None
        purchase.status = PurchaseStatus.CREATING
        await uow.commit()
    # recover_stale compares the row's updated_at (database time) with the clock.
    assert (
        await world.fulfillment.recover_stale(older_than=__import__("datetime").timedelta(0)) == 1
    )
    assert rec.attention[-1][1] == "uncertain"


async def test_no_key_and_not_linked(world: World, api: Any) -> None:
    rec = Recorder()
    world.fulfillment.listeners.append(rec)
    await world.user(1)
    o = await _bitrefill_order(world)
    await world.pay(o)
    await world.fulfillment.wait_idle()
    assert rec.attention[0][1] == "no_api_key"
    assert api.calls.call_count == 0

    unlinked = await world.product(stock=0, delivery=DeliveryType.BITREFILL, bitrefill=None)
    o2 = await world.checkout.create_order(1, unlinked.id)
    await world.pay(o2)
    await world.fulfillment.wait_idle()
    assert rec.attention[-1][1] == "not_linked"


async def test_manual_delivery_after_failure_and_refund_rules(
    shop: tuple[World, Recorder], api: Any
) -> None:
    world, rec = shop
    api.post("/invoices").respond(400, json={"error_code": "out_of_stock"})
    o = await _bitrefill_order(world)
    await world.pay(o)
    await world.fulfillment.wait_idle()
    done = await world.fulfillment.deliver_manually(o.id, "CODE-BY-HAND", admin_id=ADMIN)
    assert done.status is OrderStatus.DELIVERED
    assert rec.delivered[-1] == (o.id, "CODE-BY-HAND")

    o2 = await world.checkout.create_order(1, done.product_id)
    api.post("/invoices").respond(200, json=invoice("payment_confirmed"))
    api.get("/invoices/inv-1").respond(200, json=invoice("payment_confirmed"))
    await world.pay(o2)
    await world.fulfillment.wait_idle()
    with pytest.raises(ConflictError, match="delivery_in_progress"):
        await world.fulfillment.refund(o2.id, admin_id=ADMIN, note=None)


# --------------------------------------------------------------------------- keys


async def test_key_encrypted_masked_audited_and_overrides_env(world: World) -> None:
    info = await world.keys.info()
    assert info.source == "none" and info.masked is None
    assert await world.keys.client() is None

    await world.keys.save(KEY, admin_id=ADMIN)
    info = await world.keys.info()
    assert info.source == "db" and info.masked == "••••abcd" and info.updated_by == ADMIN
    assert await world.keys.current() == KEY
    async with world.uow() as uow:
        stored = (await uow.session.execute(select(Setting.value))).scalars().all()
        audit = (await uow.session.execute(select(AuditLog))).scalars().all()
    blob = json.dumps(list(stored))
    assert KEY not in blob  # Fernet-encrypted in the database
    assert [a.action for a in audit] == ["bitrefill.key_set"]
    assert KEY not in json.dumps(audit[0].data) and "abcd" in json.dumps(audit[0].data)

    with pytest.raises(ValidationError, match="bitrefill_key_invalid"):
        await world.keys.save("short", admin_id=ADMIN)
    with pytest.raises(ValidationError, match="bitrefill_key_invalid"):
        await world.keys.save("has whitespace in the middle!!", admin_id=ADMIN)

    await world.keys.remove(admin_id=ADMIN)
    assert (await world.keys.info()).source == "none"


async def test_env_key_is_the_fallback(world: World, settings: Any) -> None:
    from pydantic import SecretStr

    from pro_service.bitrefill.keys import BitrefillKeys

    env_settings = settings.model_copy(
        update={"bitrefill_api_key": SecretStr("env-key-000011112222")}
    )
    keys = BitrefillKeys(world.uow, world.box, env_settings, ttl=0)
    info = await keys.info()
    assert info.source == "env" and info.masked == "••••2222"
    await keys.save(KEY, admin_id=ADMIN)
    assert (await keys.info()).source == "db" and await keys.current() == KEY
    await keys.remove(admin_id=ADMIN)
    assert await keys.current() == "env-key-000011112222"


async def test_new_key_is_used_without_restart(world: World, api: Any) -> None:
    from pro_service.bitrefill.keys import BitrefillKeys

    other = BitrefillKeys(world.uow, world.box, world.keys._settings, ttl=0)  # another process
    await world.keys.save(KEY, admin_id=ADMIN)
    assert await other.current() == KEY
    await world.keys.save(KEY + "zz", admin_id=ADMIN)
    assert await other.current() == KEY + "zz"


def test_checkout_service_is_not_coupled_to_bitrefill() -> None:
    # The checkout core knows delivery only through the provider mapping.
    assert "bitrefill" not in CheckoutService.__dataclass_fields__
