"""Value objects. Money is always integer tiyin (1 so'm = 100 tiyin), never float."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import total_ordering

from pro_service.core.exceptions import ValidationError

TIYIN_PER_SUM = 100


@total_ordering
@dataclass(frozen=True, slots=True)
class Money:
    tiyin: int

    def __post_init__(self) -> None:
        if not isinstance(self.tiyin, int) or isinstance(self.tiyin, bool):
            raise TypeError("Money must be built from integer tiyin")

    @classmethod
    def from_sum(cls, sums: int) -> Money:
        return cls(sums * TIYIN_PER_SUM)

    @classmethod
    def zero(cls) -> Money:
        return cls(0)

    @property
    def sums(self) -> int:
        """Whole so'm (rounded down). Prices are entered in whole so'm in practice."""
        return self.tiyin // TIYIN_PER_SUM

    def __add__(self, other: Money) -> Money:
        return Money(self.tiyin + other.tiyin)

    def __sub__(self, other: Money) -> Money:
        return Money(self.tiyin - other.tiyin)

    def __lt__(self, other: Money) -> bool:
        return self.tiyin < other.tiyin

    def percent(self, pct: int) -> Money:
        """``pct`` percent of this amount, rounded down to whole so'm."""
        raw = self.tiyin * pct // 100
        return Money(raw - raw % TIYIN_PER_SUM)

    def clamp_min(self, minimum: Money) -> Money:
        return self if self >= minimum else minimum

    def format(self, currency: str = "so'm") -> str:
        """``75 000 so'm`` with a narrow no-break space as thousands separator."""
        whole = f"{self.sums:,}".replace(",", " ")
        return f"{whole} {currency}" if currency else whole

    def __str__(self) -> str:
        return self.format()


_ORDER_RE = re.compile(r"^\s*(?:#|bot[-\s#]?)?\s*(\d{1,12})\s*$", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class OrderId:
    """Public order identifier ``BOT-<number>`` backed by the integer primary key."""

    PREFIX = "BOT"
    value: int

    @classmethod
    def parse(cls, raw: str) -> OrderId:
        """Accepts ``BOT-652``, ``bot652``, ``#652`` or ``652``. Raises on anything else."""
        match = _ORDER_RE.match(raw or "")
        if not match:
            raise ValidationError("order_id_invalid")
        number = int(match.group(1))
        if number <= 0:
            raise ValidationError("order_id_invalid")
        return cls(number)

    def __str__(self) -> str:
        return f"{self.PREFIX}-{self.value}"
