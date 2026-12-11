"""HUMO automatic payments: unique amounts, matching, duplicates, unmatched and fallback.

Notifications go through the real ``humo_auto_pay`` parser (``process_text``) with a
client that never connects to Telegram.
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import Any, ClassVar

import pytest
from humo_auto_pay import HumoAutoPay
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from telethon.sessions import StringSession

from pro_service.core.exceptions import ConflictError, NotFoundError
from pro_service.db.models import HumoTransaction, Order, Payment, PaymentCard, Receipt
from pro_service.domain.enums import (
    HumoTxStatus,
    OrderStatus,
    PayFlow,
    ReceiptStatus,
)
from pro_service.humo.accounts import AccountStore
from pro_service.humo.listener import HumoListener
from pro_service.services.checkout import ReceiptFile

from .conftest import ADMIN, World

pytestmark = pytest.mark.integration

AUTO_CARD = "9860111122224444"


def som(tiyin: int) -> str:
    """Amount as @HUMOcardbot prints it: 45.017,00"""
    whole = tiyin // 100
    return f"{whole:,}".replace(",", ".") + f",{tiyin % 100:02d}"


def credit(tiyin: int, last4: str = AUTO_CARD[-4:]) -> str:
    return (
        "🎉 To'ldirish\n"
        f"➕ {som(tiyin)} UZS\n"
        "📍 UB Visa to Humo P2P>\n"
        f"💳 HUMOCARD *{last4}\n"
        "🕓 15:55 11.12.2026\n"
        "💰 412.350,00 UZS"
    )


def library(*cards: str) -> HumoAutoPay:
    return HumoAutoPay(1, "0" * 32, session_name=StringSession(), cards=list(cards or [AUTO_CARD]))


async def transfer(world: World, text: str, message_id: int, *, lib: HumoAutoPay | None = None):  # type: ignore[no-untyped-def]
    """The listener's path: library parses → store → the bot process matches."""
    tx = await (lib or library()).process_text(text, message_id=message_id)
    assert tx is not None, "the library did not report this notification"
    tx_id = await world.humo.store(tx, account_key="77")
    if tx_id is None:
        return None
    return await world.humo.process(tx_id)


@pytest.fixture
async def auto(world: World) -> World:
    await world.runtime.update({"payment_mode": "auto_receipt"}, admin_id=ADMIN)
    await world.auto_card(AUTO_CARD)
    await world.listener_up()
    await world.user(1)
    await world.user(2)
    return world


async def test_auto_order_gets_a_unique_amount_on_the_watched_card(auto: World) -> None:
    product = await auto.product(price=45_000, stock=3)
    first = await auto.checkout.create_order(1, product.id)
    second = await auto.checkout.create_order(2, product.id)
    for order in (first, second):
        assert order.pay_flow is PayFlow.AUTO
        assert order.card_snapshot and order.card_snapshot["number"] == AUTO_CARD
        offset = order.amount_due - order.total_tiyin
        assert 100 <= offset <= 999 * 100 and offset % 100 == 0
    assert first.amount_due != second.amount_due


async def test_exact_transfer_pays_and_delivers(auto: World) -> None:
    product = await auto.product(price=45_000, stock=2)
    order = await auto.checkout.create_order(1, product.id)
    result = await transfer(auto, credit(order.amount_due), 1001)
    assert result is not None and result.matched
    assert result.tx.status is HumoTxStatus.MATCHED and result.tx.order_id == order.id
    async with auto.uow() as uow:
        paid = await uow.orders.get(order.id)
        payment = (
            await uow.session.execute(select(Payment).where(Payment.order_id == order.id))
        ).scalar_one()
    assert paid is not None and paid.status is OrderStatus.DELIVERED
    assert payment.provider == "humo" and payment.amount_tiyin == order.amount_due


async def test_a_notification_is_stored_once(auto: World) -> None:
    product = await auto.product(price=30_000)
    order = await auto.checkout.create_order(1, product.id)
    text = credit(order.amount_due)
    assert (await transfer(auto, text, 2001)) is not None
    # The same Telegram message again (e.g. after a listener restart): ignored.
    assert await transfer(auto, text, 2001, lib=library()) is None
    async with auto.uow() as uow:
        rows = (await uow.session.execute(select(HumoTransaction))).scalars().all()
    assert len(rows) == 1
    # Processing a stored transfer twice does nothing the second time.
    assert await auto.humo.process(rows[0].id) is None


async def test_second_payment_for_the_same_order_is_unmatched(auto: World) -> None:
    product = await auto.product(price=30_000)
    order = await auto.checkout.create_order(1, product.id)
    await transfer(auto, credit(order.amount_due), 3001)
    again = await transfer(auto, credit(order.amount_due), 3002)
    assert again is not None and not again.matched
    assert again.tx.status is HumoTxStatus.UNMATCHED
    assert again.tx.reason == "duplicate_payment" and again.tx.suggested_order_id == order.id


async def test_wrong_amount_is_unmatched_then_attached_by_an_admin(auto: World) -> None:
    product = await auto.product(price=30_000)
    order = await auto.checkout.create_order(1, product.id)
    # The customer sent the base price without the unique tail.
    result = await transfer(auto, credit(order.total_tiyin), 4001)
    assert result is not None and not result.matched
    assert result.tx.reason == "wrong_amount" and result.tx.suggested_order_id == order.id

    decision = await auto.humo.attach(result.tx.id, order.public_id, admin_id=ADMIN)
    assert decision.handled and decision.outcome is not None
    assert decision.tx.status is HumoTxStatus.ATTACHED
    # A second admin is too late.
    late = await auto.humo.attach(result.tx.id, order.public_id, admin_id=ADMIN + 1)
    assert not late.handled
    async with auto.uow() as uow:
        paid = await uow.orders.get(order.id)
    assert paid is not None and paid.status is OrderStatus.DELIVERED


async def test_late_payment_after_expiry_can_be_attached(auto: World) -> None:
    product = await auto.product(price=30_000, stock=1)
    order = await auto.checkout.create_order(1, product.id)
    auto.clock.advance(minutes=31)
    assert [o.id for o in await auto.checkout.expire_due()] == [order.id]

    result = await transfer(auto, credit(order.amount_due), 5001)
    assert result is not None and result.tx.reason == "late"
    assert result.tx.suggested_order_id == order.id
    decision = await auto.humo.attach(result.tx.id, order.id, admin_id=ADMIN)
    assert decision.outcome is not None
    async with auto.uow() as uow:
        paid = await uow.orders.get(order.id)
    # The stock item released on expiry is reserved again and delivered.
    assert paid is not None and paid.status is OrderStatus.DELIVERED


async def test_attach_refuses_paid_or_unknown_orders(auto: World) -> None:
    product = await auto.product(price=30_000)
    order = await auto.checkout.create_order(1, product.id)
    await transfer(auto, credit(order.amount_due), 6001)
    stray = await transfer(auto, credit(1_234_500), 6002)
    assert stray is not None and stray.tx.reason == "no_order"
    with pytest.raises(ConflictError, match="order_already_paid"):
        await auto.humo.attach(stray.tx.id, order.id, admin_id=ADMIN)
    with pytest.raises(NotFoundError):
        await auto.humo.attach(stray.tx.id, 99_999, admin_id=ADMIN)


async def test_dismissed_transfers_cannot_be_attached(auto: World) -> None:
    stray = await transfer(auto, credit(777_700), 7001)
    assert stray is not None
    done = await auto.humo.dismiss(
        stray.tx.id, HumoTxStatus.REFUNDED, admin_id=ADMIN, note="sent back"
    )
    assert done.handled and done.tx.status is HumoTxStatus.REFUNDED
    again = await auto.humo.dismiss(stray.tx.id, HumoTxStatus.IGNORED, admin_id=ADMIN)
    assert not again.handled


async def test_outgoing_reversal_and_other_cards_are_not_payments(auto: World) -> None:
    lib = library()
    debit = credit(100_000).replace("🎉 To'ldirish", "💸 To'lov").replace("➕", "➖")
    reversal = credit(100_000).replace("🎉 To'ldirish", "❌ Karta amaliyotlarini bekor qilish")
    other_card = credit(100_000, last4="9999")
    for i, text in enumerate((debit, reversal, other_card, "Salom!")):
        assert await lib.process_text(text, message_id=8000 + i) is None


async def test_amounts_are_unique_per_card_and_run_out_safely(auto: World) -> None:
    await auto.runtime.update({"amount_offset_min": 1, "amount_offset_max": 2}, admin_id=ADMIN)
    await auto.user(3)
    product = await auto.product(price=10_000, stock=5)
    a = await auto.checkout.create_order(1, product.id)
    b = await auto.checkout.create_order(2, product.id)
    assert {a.amount_due - a.total_tiyin, b.amount_due - b.total_tiyin} == {100, 200}
    with pytest.raises(ConflictError, match="payments_busy"):
        await auto.checkout.create_order(3, product.id)
    # The database itself refuses two payable orders with the same card and amount.
    async with auto.uow() as uow:
        clone = await uow.orders.get(b.id)
        assert clone is not None
        clone.pay_tiyin = a.amount_due
        with pytest.raises(IntegrityError):
            await uow.flush()


async def test_amount_conflict_is_retried(auto: World, monkeypatch: pytest.MonkeyPatch) -> None:
    await auto.runtime.update({"amount_offset_min": 1, "amount_offset_max": 2}, admin_id=ADMIN)
    product = await auto.product(price=10_000, stock=5)
    first = await auto.checkout.create_order(1, product.id)

    from pro_service.db.repositories.orders import OrderRepository

    real = OrderRepository.open_auto_amounts
    calls = {"n": 0}

    async def blind_once(self: Any, card_id: int, *, exclude: int | None = None) -> set[int]:
        calls["n"] += 1
        return set() if calls["n"] == 1 else await real(self, card_id, exclude=exclude)

    monkeypatch.setattr(OrderRepository, "open_auto_amounts", blind_once)
    taken = (first.amount_due - first.total_tiyin) // 100

    class Colliding:
        """Picks the offset ``first`` already uses whenever it is offered."""

        def choice(self, seq: list[int]) -> int:
            return taken if taken in seq else seq[0]

    monkeypatch.setattr(auto.checkout, "rng", Colliding())
    # A race: the first pick collides with ``first``; the unique index refuses it and the
    # next attempt (with fresh data) takes the free offset.
    second = await auto.checkout.create_order(2, product.id)
    assert second.amount_due != first.amount_due
    assert calls["n"] >= 2


async def test_listener_down_falls_back_to_receipts(auto: World) -> None:
    product = await auto.product(price=20_000, stock=5)
    await auto.listener_up(False)
    order = await auto.checkout.create_order(1, product.id)
    assert order.pay_flow is PayFlow.RECEIPT and order.amount_due == order.total_tiyin
    assert order.auto_card_id is None

    await auto.runtime.update({"listener_down_fallback": False}, admin_id=ADMIN)
    with pytest.raises(ConflictError, match="payments_unavailable"):
        await auto.checkout.create_order(2, product.id)

    await auto.runtime.update({"payment_mode": "manual"}, admin_id=ADMIN)
    await auto.listener_up()
    manual = await auto.checkout.create_order(2, product.id)
    assert manual.pay_flow is PayFlow.RECEIPT


async def test_no_watched_card_means_receipts(world: World) -> None:
    await world.runtime.update({"payment_mode": "auto_receipt"}, admin_id=ADMIN)
    await world.listener_up()
    await world.user(1)
    product = await world.product(price=20_000)
    order = await world.checkout.create_order(1, product.id)
    assert order.pay_flow is PayFlow.RECEIPT


async def test_auto_mode_refuses_receipts_while_listening(auto: World) -> None:
    await auto.runtime.update({"payment_mode": "auto"}, admin_id=ADMIN)
    product = await auto.product(price=20_000)
    order = await auto.checkout.create_order(1, product.id)
    assert not await auto.checkout.receipts_allowed(order)
    with pytest.raises(ConflictError, match="receipt_not_needed"):
        await auto.checkout.submit_receipt(order.id, 1, ReceiptFile(kind="photo", file_id="f"))
    # The listener dropped: the customer may prove the payment with a receipt.
    await auto.listener_up(False)
    assert await auto.checkout.receipts_allowed(order)


async def test_transfer_during_receipt_review_pays_the_order(auto: World) -> None:
    product = await auto.product(price=20_000)
    order = await auto.checkout.create_order(1, product.id)
    await auto.receipt(order.id, 1)
    result = await transfer(auto, credit(order.amount_due), 9001)
    assert result is not None and result.matched
    async with auto.uow() as uow:
        receipt = (
            await uow.session.execute(select(Receipt).where(Receipt.order_id == order.id))
        ).scalar_one()
    assert receipt.status is ReceiptStatus.SUPERSEDED
    # The admin's late «Approve» is harmless.
    review = await auto.checkout.approve(order.id, admin_id=ADMIN)
    assert not review.handled


async def test_watched_cards_need_distinct_last_digits(auto: World) -> None:
    from pro_service.core.exceptions import ValidationError
    from pro_service.services.cards import CardInput

    with pytest.raises(ValidationError, match="card_last4_duplicate"):
        await auto.cards.save(
            CardInput(number="9860000000004444", holder_name="X", auto_enabled=True),
            admin_id=ADMIN,
        )
    version = await auto.board.config_version()
    card = await auto.cards.save(
        CardInput(number="9860000000005555", holder_name="Y", label="Second", auto_enabled=True),
        admin_id=ADMIN,
    )
    assert card.auto_enabled and card.label == "Second"
    assert await auto.board.config_version() == version + 1  # the listener is told


# --------------------------------------------------------------------------- listener


class FakeTelegram:
    def __init__(self) -> None:
        self.connected = True

    def is_connected(self) -> bool:
        return self.connected

    async def get_entity(self, name: str) -> str:
        return name

    async def get_messages(self, entity: Any, limit: int = 50) -> list[Any]:
        return []


class FakeHumo:
    """Stands in for HumoAutoPay: records calls, lets the test push notifications."""

    instances: ClassVar[list[FakeHumo]] = []

    def __init__(self, cards: list[str]) -> None:
        self.cards = list(cards)
        self.client = FakeTelegram()
        self.callback: Any = None
        self.stopped = False
        self.lib = library(*cards)
        FakeHumo.instances.append(self)

    def add_card(self, card: Any) -> None:
        self.cards.append(str(card))
        self.lib.add_card(card)

    def remove_card(self, card: Any) -> None:
        self.cards.remove(str(card))

    async def start(self, callback: Any = None, *, block: bool = True) -> None:
        self.callback = callback

    async def stop(self) -> None:
        self.stopped = True

    async def process_text(self, text: str | None, message_id: int | None = None) -> Any:
        return await self.lib.process_text(text, message_id=message_id)

    async def push(self, text: str, message_id: int) -> None:
        tx = await self.lib.process_text(text, message_id=message_id)
        assert tx is not None and self.callback is not None
        await self.callback(tx)


async def _until(predicate: Any) -> None:
    async with asyncio.timeout(5):
        while not await predicate():  # noqa: ASYNC110
            await asyncio.sleep(0.02)


async def test_listener_process_stores_follows_cards_and_restarts(auto: World) -> None:
    FakeHumo.instances.clear()
    store = AccountStore(auto.uow, auto.box, auto.board)
    listener = HumoListener(
        store,
        auto.humo,
        auto.runtime,
        auto.board,
        factory=lambda config, cards, bot: FakeHumo(cards),
        tick=0.02,
    )
    task = asyncio.create_task(listener.run_forever())
    try:
        await _until(lambda: _state(auto, "not_configured"))
        await store.save(
            api_id=1,
            api_hash="0" * 32,
            phone="+998901234567",
            session="session-string",
            tg_user_id=77,
            account_name="Shop (@shop)",
            admin_id=ADMIN,
        )
        await _until(lambda: _state(auto, "connected"))
        fake = FakeHumo.instances[-1]
        assert fake.cards == [AUTO_CARD]

        product = await auto.product(price=12_000)
        order = await auto.checkout.create_order(1, product.id)
        await fake.push(credit(order.amount_due), 11)
        async with auto.uow() as uow:
            stored = (await uow.session.execute(select(HumoTransaction))).scalar_one()
        assert stored.status is HumoTxStatus.NEW and stored.dedup_key == "77:11"
        assert (await auto.board.read()).last_tx is not None

        # A new watched card is added to the running client, no reconnect.
        await auto.cards.save(_card_input("9860000000006666"), admin_id=ADMIN)
        await _until(lambda: _has_card(fake, "9860000000006666"))
        assert len(FakeHumo.instances) == 1

        await auto.board.command("restart")
        await _until(lambda: _count(2))
        assert fake.stopped
    finally:
        listener.stop()
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.wait_for(task, 5)
    assert (await auto.board.read()).state == "disconnected"


def _card_input(number: str) -> Any:
    from pro_service.services.cards import CardInput

    return CardInput(number=number, holder_name="Z", auto_enabled=True)


async def _state(world: World, state: str) -> bool:
    return (await world.board.read()).state == state


async def _has_card(fake: FakeHumo, number: str) -> bool:
    return number in fake.cards


async def _count(n: int) -> bool:
    return len(FakeHumo.instances) >= n


async def test_store_skips_transfers_to_cards_we_do_not_watch(auto: World) -> None:
    lib = HumoAutoPay(1, "0" * 32, session_name=StringSession())  # no cards: reports any card
    tx = await lib.process_text(credit(50_000, last4="1212"), message_id=1)
    assert tx is not None
    tx_id = await auto.humo.store(tx, account_key="77")
    assert tx_id is not None
    result = await auto.humo.process(tx_id)
    assert result is not None and result.tx.reason == "unknown_card"


async def test_unmatched_queue_search(auto: World) -> None:
    await transfer(auto, credit(1_111_100), 12001)
    rows, total = await auto.humo.search(statuses=[HumoTxStatus.UNMATCHED], q="4444")
    assert total == 1 and rows[0].card_last4 == "4444"
    rows, total = await auto.humo.search(q="11111")
    assert total == 1
    assert await auto.humo.unmatched_count() == 1
    order_rows, _ = await auto.humo.search(q="BOT-")
    assert order_rows == []


async def test_card_snapshot_and_order_models(auto: World) -> None:
    product = await auto.product(price=10_000)
    order = await auto.checkout.create_order(1, product.id)
    async with auto.uow() as uow:
        stored = await uow.orders.get(order.id)
        card = (
            await uow.session.execute(select(PaymentCard).where(PaymentCard.number == AUTO_CARD))
        ).scalar_one()
    assert isinstance(stored, Order) and stored.auto_card_id == card.id
