"""Pricing engine, rates, Bitrefill sync and the pre-purchase price check (mocked HTTP)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest
import respx
from sqlalchemy import select

from pro_service.core.exceptions import ConflictError, ValidationError
from pro_service.db.models import AuditLog, Order, PriceChange, Product
from pro_service.domain.enums import DeliveryType, OrderStatus, PriceMode
from pro_service.services.admin import ProductChanges
from pro_service.services.catalog import CatalogService
from pro_service.services.fx import CBU_URL, fetch_cbu_rates
from pro_service.services.pricing import PriceInput

from .conftest import ADMIN, BITREFILL_URL, World

pytestmark = pytest.mark.integration

KEY = "bitrefill-personal-key-0123456789abcd"


def steam(price: float = 10.0, *, in_stock: bool = True, packages: bool = True) -> dict[str, Any]:
    return {
        "data": {
            "id": "steam-usa",
            "name": "Steam USA",
            "currency": "USD",
            "in_stock": in_stock,
            "packages": [{"package_id": "steam-usa<&>10", "value": "10", "price": price}]
            if packages
            else [],
        }
    }


@pytest.fixture
def bitrefill() -> Any:
    with respx.mock(base_url=BITREFILL_URL, assert_all_called=False) as router:
        router.get("/products/steam-usa", name="product").respond(200, json=steam())
        router.get("/accounts/balance", name="balance").respond(
            200, json={"data": {"balance": 500, "currency": "USD"}}
        )
        yield router


async def linked(world: World, *, cost: str = "10", mode: PriceMode = PriceMode.MARKUP) -> Product:
    product = await world.product(
        price=100_000,
        stock=0,
        delivery=DeliveryType.BITREFILL,
        bitrefill="steam-usa",
        package="steam-usa<&>10",
    )
    async with world.uow() as uow:
        row = await uow.products.get(product.id, for_update=True)
        assert row is not None
        row.bitrefill_cost = cost
        row.bitrefill_currency = "USD"
        row.price_mode = mode
        await uow.commit()
        return row


async def price_of(world: World, product_id: int) -> Product:
    async with world.uow() as uow:
        row = await uow.products.get(product_id)
    assert row is not None
    return row


async def manual_rate(world: World, usd: float, **rules: object) -> None:
    await world.runtime.update(
        {"fx_mode": "manual", "fx_manual_rates": {"USD": usd}, "price_rounding": 1000, **rules},
        admin_id=ADMIN,
    )


async def test_markup_prices_follow_the_rate_with_history(world: World) -> None:
    product = await linked(world)
    await manual_rate(world, 12_000)
    report = await world.pricing.reprice_all("rate")
    assert [(p.id, new) for p, _, new in report.changed] == [(product.id, 144_000_00)]
    await manual_rate(world, 12_500)
    await world.pricing.reprice_all("rate")
    assert (await price_of(world, product.id)).price_tiyin == 150_000_00
    history = await world.pricing.history(product.id)
    assert [h.price_tiyin for h in history] == [150_000_00, 144_000_00]
    assert history[0].rate == "12500.0" and history[0].reason == "rate"


async def test_auto_rates_from_the_central_bank(world: World) -> None:
    payload = [{"Ccy": "USD", "Nominal": "1", "Rate": "12147.71", "Date": "11.12.2026"}]
    with respx.mock(assert_all_called=True) as router:
        router.get(CBU_URL).respond(200, json=payload)
        rates = await fetch_cbu_rates()
    await world.pricing.store_rates(rates)
    current = await world.pricing.rates()
    assert current.source == "auto" and current.rate("USD") == Decimal("12147.710000")
    assert current.rate_date == "11.12.2026"
    await world.runtime.update({"fx_buffer_percent": 2}, admin_id=ADMIN)
    product = await linked(world)
    await world.pricing.reprice_all("rate")
    # 10 × 12 147.71 × 1.02 = 123 906.64 → +20 % = 148 687.97 → rounded up to 149 000
    assert (await price_of(world, product.id)).price_tiyin == 149_000_00


async def test_admin_price_guard_and_manual_mode(world: World) -> None:
    product = await linked(world)
    await manual_rate(world, 12_000, min_profit_uzs=5_000)
    with pytest.raises(ValidationError, match="price_below_min_profit"):
        await world.pricing.apply(
            product.id, PriceInput(mode=PriceMode.MANUAL, price_tiyin=121_000_00), admin_id=ADMIN
        )
    preview = await world.pricing.preview(product.id, PriceInput(markup_percent=50))
    assert preview.price_tiyin == 180_000_00
    saved = await world.pricing.apply(
        product.id, PriceInput(mode=PriceMode.MANUAL, price_tiyin=139_900_00), admin_id=ADMIN
    )
    assert saved.mode is PriceMode.MANUAL and saved.profit_tiyin == 19_900_00
    # A manual price never moves with the rate…
    await manual_rate(world, 13_500, min_profit_uzs=5_000)  # cost 135 000, floor 140 000
    report = await world.pricing.reprice_all("rate")
    assert report.changed == []
    # …but when it no longer covers cost + minimum profit, it is flagged once.
    assert [p.id for p in report.unprofitable] == [product.id]
    again = await world.pricing.reprice_all("rate")
    assert again.unprofitable == []
    assert (await price_of(world, product.id)).unprofitable_since is not None
    await manual_rate(world, 12_000, min_profit_uzs=5_000)
    back = await world.pricing.reprice_all("rate")
    assert [p.id for p in back.recovered] == [product.id]
    async with world.uow() as uow:
        audit = (
            (await uow.session.execute(select(AuditLog).where(AuditLog.action == "pricing.update")))
            .scalars()
            .all()
        )
    assert len(audit) == 1


async def test_markup_mode_needs_a_known_cost(world: World) -> None:
    product = await world.product(price=50_000, stock=1)
    with pytest.raises(ValidationError, match="pricing_no_cost"):
        await world.pricing.apply(product.id, PriceInput(mode=PriceMode.MARKUP), admin_id=ADMIN)
    with pytest.raises(ValidationError, match="cost_currency_invalid"):
        await world.pricing.apply(
            product.id, PriceInput(cost_amount="3", cost_currency="EUR"), admin_id=ADMIN
        )
    await manual_rate(world, 12_000)
    result = await world.pricing.apply(
        product.id,
        PriceInput(mode=PriceMode.MARKUP, markup_percent=25, cost_amount="3", cost_currency="USD"),
        admin_id=ADMIN,
    )
    assert result.cost_tiyin == 36_000_00 and result.price_tiyin == 45_000_00
    row = await price_of(world, product.id)
    assert row.cost_amount == "3" and row.markup_percent == 25
    bitrefill_product = await linked(world)
    with pytest.raises(ValidationError, match="cost_from_provider"):
        await world.pricing.apply(
            bitrefill_product.id, PriceInput(cost_amount="1", cost_currency="USD"), admin_id=ADMIN
        )


async def test_bulk_and_category_markup(world: World) -> None:
    await manual_rate(world, 12_000, min_profit_percent=10)
    a = await linked(world)
    b = await linked(world, cost="20")
    # A markup below the minimum profit is lifted to the floor, never sold at a loss.
    result = await world.pricing.bulk(
        PriceInput(markup_percent=5), admin_id=ADMIN, product_ids=[a.id, b.id]
    )
    assert result.applied == 2 and result.blocked == []
    assert (await price_of(world, a.id)).price_tiyin == 132_000_00  # cost 120 000 + 10 %
    result = await world.pricing.bulk(PriceInput(markup_percent=30), admin_id=ADMIN)
    assert result.applied >= 2
    assert (await price_of(world, a.id)).price_tiyin == 156_000_00
    # Back to the category's markup: clear the product override, set 40 % on the category.
    await world.pricing.bulk(
        PriceInput(clear_markup=True), admin_id=ADMIN, category_id=a.category_id
    )
    await world.pricing.set_category_markup(a.category_id, 40, admin_id=ADMIN)
    assert (await price_of(world, a.id)).price_tiyin == 168_000_00
    with pytest.raises(ValidationError, match="markup_invalid"):
        await world.pricing.set_category_markup(a.category_id, 5000, admin_id=ADMIN)


async def test_editor_price_switches_to_manual(world: World) -> None:
    from pro_service.services.admin import AdminService

    product = await linked(world)
    admin = AdminService(
        uow=world.uow, checkout=world.checkout, box=world.box, super_admin_ids=frozenset({ADMIN})
    )
    await admin.update_product(product.id, ProductChanges(price=155_000_00), admin_id=ADMIN)
    row = await price_of(world, product.id)
    assert row.price_mode is PriceMode.MANUAL and row.price_tiyin == 155_000_00
    assert (await world.pricing.history(product.id))[0].reason == "admin"


async def test_sync_updates_cost_availability_and_prices(world: World, bitrefill: Any) -> None:
    await world.keys.save(KEY, admin_id=ADMIN)
    await manual_rate(world, 12_000)
    product = await linked(world, cost="9")
    bitrefill.routes["product"].respond(200, json=steam(11.0))
    report = await world.sync.sync()
    assert report.checked == 1 and report.updated == 1
    row = await price_of(world, product.id)
    assert row.bitrefill_cost == "11.0" and row.bitrefill_currency == "USD"
    assert row.price_tiyin == 159_000_00 and row.provider_synced_at is not None
    assert row.bitrefill_packages[0]["id"] == "steam-usa<&>10"
    assert not await world.sync.due()

    bitrefill.routes["product"].respond(200, json=steam(in_stock=False))
    gone = await world.sync.sync()
    assert [p.id for p in gone.went_unavailable] == [product.id]
    assert not (await price_of(world, product.id)).provider_available
    # Off sale: hidden from the catalog when the admin chose so, never orderable.
    await world.user(1)
    with pytest.raises(ConflictError, match="product_unavailable"):
        await world.checkout.create_order(1, product.id)
    catalog = CatalogService(world.uow, world.runtime)
    assert any(
        v.product.id == product.id and not v.in_stock for v in (await catalog.products()).items
    )
    await world.runtime.update({"unavailable_hidden": True}, admin_id=ADMIN)
    assert all(v.product.id != product.id for v in (await catalog.products()).items)

    bitrefill.routes["product"].respond(200, json=steam(11.0))
    back = await world.sync.sync()
    assert [p.id for p in back.came_back] == [product.id]


async def test_sync_keeps_products_on_api_trouble(world: World, bitrefill: Any) -> None:
    await world.keys.save(KEY, admin_id=ADMIN)
    product = await linked(world)
    bitrefill.routes["product"].respond(503)
    report = await world.sync.sync()
    assert report.errors == 1 and report.checked == 0
    row = await price_of(world, product.id)
    assert row.provider_available and row.provider_error == "api_down"
    bitrefill.routes["product"].respond(404, json={"message": "Product not found."})
    await world.sync.sync()
    assert not (await price_of(world, product.id)).provider_available


async def test_sync_without_key_is_refused(world: World) -> None:
    with pytest.raises(ConflictError, match="bitrefill_no_api_key"):
        await world.sync.sync()


async def _paid_bitrefill_order(world: World) -> Order:
    product = await linked(world, cost="10")
    await world.user(1)
    order = await world.checkout.create_order(1, product.id)
    assert order.cost_amount == "10" and order.cost_currency == "USD"
    await world.pay(order)
    await world.fulfillment.wait_idle()
    async with world.uow() as uow:
        fresh = await uow.orders.get(order.id)
    assert fresh is not None
    return fresh


async def test_cost_rise_beyond_tolerance_needs_attention(world: World, bitrefill: Any) -> None:
    await world.keys.save(KEY, admin_id=ADMIN)
    bitrefill.routes["product"].respond(200, json=steam(10.8))  # +8 % > 5 %
    invoices = bitrefill.post("/invoices").respond(500)
    order = await _paid_bitrefill_order(world)
    assert order.status is OrderStatus.NEEDS_ATTENTION
    assert order.attention_reason == "cost_increased"
    assert not invoices.called  # nothing was bought
    # The admin decides to buy at the higher price.
    bitrefill.post("/invoices").respond(
        200, json={"data": {"id": "inv-9", "status": "complete", "orders": [{"id": "o-9"}]}}
    )
    bitrefill.get("/invoices/inv-9").respond(
        200, json={"data": {"id": "inv-9", "status": "complete", "orders": [{"id": "o-9"}]}}
    )
    bitrefill.get("/orders/o-9").respond(
        200, json={"data": {"id": "o-9", "status": "delivered", "redemption_info": {"code": "C"}}}
    )
    done = await world.fulfillment.retry(order.id, admin_id=ADMIN, force=True)
    assert done.status is OrderStatus.DELIVERED


async def test_low_balance_blocks_the_purchase(world: World, bitrefill: Any) -> None:
    await world.keys.save(KEY, admin_id=ADMIN)
    bitrefill.routes["balance"].respond(200, json={"data": {"balance": 3, "currency": "USD"}})
    invoices = bitrefill.post("/invoices").respond(500)
    order = await _paid_bitrefill_order(world)
    assert order.status is OrderStatus.NEEDS_ATTENTION
    assert order.attention_reason == "balance_too_low"
    assert not invoices.called


async def test_unavailable_at_purchase_time(world: World, bitrefill: Any) -> None:
    await world.keys.save(KEY, admin_id=ADMIN)
    bitrefill.routes["product"].respond(200, json=steam(packages=False))
    order = await _paid_bitrefill_order(world)
    assert order.attention_reason == "unavailable_product"
    async with world.uow() as uow:
        changes = (await uow.session.execute(select(PriceChange))).scalars().all()
    assert changes == []
