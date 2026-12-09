import pytest

from pro_service.core.exceptions import ValidationError
from pro_service.domain.values import Money, OrderId


def test_money_is_integer_tiyin() -> None:
    m = Money.from_sum(75_000)
    assert m.tiyin == 7_500_000
    assert m.sums == 75_000
    with pytest.raises(TypeError):
        Money(1.5)  # type: ignore[arg-type]


def test_money_arithmetic_and_format() -> None:
    total = Money.from_sum(100_000) - Money.from_sum(10_000) + Money.from_sum(5)
    assert total.sums == 90_005
    assert total.format() == "90 005 so'm"
    assert Money.from_sum(1_290_000).format("") == "1 290 000"
    assert Money.from_sum(99_999).percent(10) == Money.from_sum(9_999)
    assert Money(-5).clamp_min(Money.zero()) == Money.zero()
    assert Money.from_sum(1) < Money.from_sum(2)


@pytest.mark.parametrize(
    ("raw", "value"),
    [("BOT-652", 652), ("bot652", 652), ("#17", 17), (" 9 ", 9), ("Bot 33", 33)],
)
def test_order_id_parse(raw: str, value: int) -> None:
    assert OrderId.parse(raw).value == value
    assert str(OrderId.parse(raw)) == f"BOT-{value}"


@pytest.mark.parametrize("raw", ["", "BOT-", "BOT-abc", "ORDER-5", "0", "BOT--5", "12345678901234"])
def test_order_id_rejects_garbage(raw: str) -> None:
    with pytest.raises(ValidationError) as err:
        OrderId.parse(raw)
    assert err.value.code == "order_id_invalid"
