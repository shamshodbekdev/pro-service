"""Pricing rules, Central Bank rate parsing and Bitrefill link state (pure functions)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from pro_service.bitrefill.client import parse_product
from pro_service.db.models import Category, Product
from pro_service.domain.enums import DeliveryType, PriceMode
from pro_service.services.fx import RatesUnavailableError, parse_cbu
from pro_service.services.pricing import (
    Rates,
    cost_in_tiyin,
    effective_markup,
    min_price_tiyin,
    quote,
    round_price,
)
from pro_service.services.provider_sync import link_state
from pro_service.services.settings import RuntimeSettings

USD = Rates({"USD": Decimal("12000")}, "manual")


def settings(**kw: object) -> RuntimeSettings:
    base: dict[str, object] = {"price_rounding": 0, "price_ending": 0, "default_markup_percent": 20}
    base.update(kw)
    return RuntimeSettings.model_validate(base)


def bitrefill_product(cost: str | None = "10", **kw: object) -> Product:
    fields: dict[str, object] = {
        "id": 1,
        "price_tiyin": 100_000_00,
        "price_mode": PriceMode.MARKUP,
        "delivery_type": DeliveryType.BITREFILL,
        "bitrefill_product_id": "steam-usa",
        "bitrefill_package_id": "steam-usa<&>10",
        "bitrefill_cost": cost,
        "bitrefill_currency": "USD",
        "markup_percent": None,
    }
    fields.update(kw)
    return Product(**fields)


@pytest.mark.parametrize(
    ("tiyin", "step", "ending", "expected_som"),
    [
        (12_345_67, 0, 0, 12_346),  # whole so'm, rounded up
        (12_345_67, 100, 0, 12_400),
        (12_345_67, 500, 0, 12_500),
        (12_345_67, 1000, 0, 13_000),
        (12_345_67, 0, 900, 12_900),  # «nice» ending, never below the price
        (12_950_00, 0, 900, 13_900),
        (13_000_00, 1000, 900, 13_900),
        (12_000_00, 1000, 0, 12_000),  # already round
    ],
)
def test_round_price(tiyin: int, step: int, ending: int, expected_som: int) -> None:
    assert (
        round_price(tiyin, settings(price_rounding=step, price_ending=ending)) == expected_som * 100
    )


def test_cost_in_tiyin_applies_the_buffer_to_foreign_currency_only() -> None:
    rates = Rates({"USD": Decimal("12000")}, "auto", buffer_percent=Decimal("2"))
    assert cost_in_tiyin(Decimal("10"), "USD", rates) == 122_400_00  # 10 × 12 000 × 1.02
    assert cost_in_tiyin(Decimal("5000"), "UZS", rates) == 5_000_00
    assert cost_in_tiyin(Decimal("1"), "EUR", rates) is None  # no rate


def test_minimum_profit_takes_the_larger_rule() -> None:
    s = settings(min_profit_uzs=5_000, min_profit_percent=10)
    assert min_price_tiyin(100_000_00, s) == 110_000_00  # 10 % > 5 000
    assert min_price_tiyin(10_000_00, s) == 15_000_00  # 5 000 > 10 %


def test_markup_override_order_product_category_default() -> None:
    s = settings(default_markup_percent=15)
    category = Category(markup_percent=25.0)
    assert effective_markup(bitrefill_product(), None, s) == (15, "default")
    assert effective_markup(bitrefill_product(), category, s) == (25.0, "category")
    assert effective_markup(bitrefill_product(markup_percent=40.0), category, s) == (
        40.0,
        "product",
    )


def test_markup_quote_and_profit() -> None:
    q = quote(bitrefill_product(), settings(price_rounding=1000), USD)
    assert q.cost_tiyin == 120_000_00
    assert q.price_tiyin == 144_000_00  # +20 %, already a multiple of 1 000
    assert q.profit_tiyin == 24_000_00 and q.profit_percent == 20.0
    assert not q.unprofitable and q.problem is None


def test_markup_price_never_goes_below_the_profit_floor() -> None:
    q = quote(bitrefill_product(markup_percent=1.0), settings(min_profit_uzs=10_000), USD)
    assert q.price_tiyin == 130_000_00 and not q.unprofitable


def test_manual_price_below_floor_is_unprofitable() -> None:
    product = bitrefill_product(price_mode=PriceMode.MANUAL, price_tiyin=121_000_00)
    q = quote(product, settings(min_profit_uzs=5_000), USD)
    assert q.mode is PriceMode.MANUAL and q.price_tiyin == 121_000_00
    assert q.unprofitable and q.min_price_tiyin == 125_000_00


def test_missing_cost_or_rate_keeps_the_price() -> None:
    no_cost = quote(bitrefill_product(cost=None), settings(), USD)
    assert no_cost.problem == "no_cost" and no_cost.price_tiyin == 100_000_00
    no_rate = quote(bitrefill_product(bitrefill_currency="EUR"), settings(), USD)
    assert no_rate.problem == "no_rate" and no_rate.cost_tiyin is None


def test_preview_with_unsaved_values() -> None:
    product = bitrefill_product()
    q = quote(product, settings(), USD, markup=50, use_markup_override=True)
    assert q.price_tiyin == 180_000_00 and q.markup_source == "product"
    manual = quote(product, settings(), USD, mode=PriceMode.MANUAL, manual_price_tiyin=99_00)
    assert manual.price_tiyin == 99_00 and manual.unprofitable  # below cost itself
    stock = Product(
        price_tiyin=50_000_00,
        price_mode=PriceMode.MANUAL,
        delivery_type=DeliveryType.STOCK,
        markup_percent=None,
    )
    typed = quote(stock, settings(), USD, cost=(Decimal("3"), "USD"))
    assert typed.cost_tiyin == 36_000_00 and typed.profit_tiyin == 14_000_00


def test_settings_validation() -> None:
    with pytest.raises(ValueError):
        settings(amount_offset_min=10, amount_offset_max=5)
    with pytest.raises(ValueError):
        settings(price_rounding=1000, price_ending=1000)
    s = settings(fx_manual_rates={"usd": 12800, "eur": 0}, humo_bot_username="HUMOcardbot")
    assert s.fx_manual_rates == {"USD": 12800.0}
    assert s.humo_bot_username == "@HUMOcardbot"


def test_parse_cbu_divides_by_nominal_and_skips_bad_rows() -> None:
    rates = parse_cbu(
        [
            {"Ccy": "USD", "Nominal": "1", "Rate": "12147.71", "Date": "11.12.2026"},
            {"Ccy": "JPY", "Nominal": "10", "Rate": "812.50", "Date": "11.12.2026"},
            {"Ccy": "XXX", "Nominal": "1", "Rate": "oops"},
            "garbage",
        ]
    )
    assert rates["USD"] == (Decimal("12147.710000"), "11.12.2026")
    assert rates["JPY"][0] == Decimal("81.250000")
    assert "XXX" not in rates
    with pytest.raises(RatesUnavailableError):
        parse_cbu([{"Ccy": "EUR", "Nominal": "1", "Rate": "13000"}])
    with pytest.raises(RatesUnavailableError):
        parse_cbu({"error": "maintenance"})


def test_link_state_for_packages_and_ranges() -> None:
    info = parse_product(
        {
            "id": "steam-usa",
            "in_stock": True,
            "currency": "USD",
            "packages": [{"package_id": "steam-usa<&>10", "value": "10", "price": 10.4}],
            "range": {"min": 5, "max": 100, "step": 1, "price_rate": 1.03},
        }
    )
    linked = bitrefill_product()
    assert link_state(linked, info).cost == Decimal("10.4")
    by_value = bitrefill_product(bitrefill_package_id=None, bitrefill_value="20")
    state = link_state(by_value, info)
    assert state.available and state.cost == Decimal("20.60")
    gone = bitrefill_product(bitrefill_package_id="steam-usa<&>50")
    assert link_state(gone, info).error == "package_gone"
    out = parse_product({"id": "steam-usa", "in_stock": False, "packages": []})
    assert link_state(linked, out).error == "out_of_stock"
    outside = bitrefill_product(bitrefill_package_id=None, bitrefill_value="500")
    assert not link_state(outside, info).available
