"""Official exchange rates from the Central Bank of Uzbekistan (cbu.uz).

``GET https://cbu.uz/uz/arkhiv-kursov-valyut/json/`` returns today's rates for every
published currency::

    [{"Ccy": "USD", "Nominal": "1", "Rate": "12147.71", "Date": "11.12.2026", ...}, ...]

``Rate`` is the price in so'm of ``Nominal`` units, so one unit costs ``Rate / Nominal``.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from pro_service.core.logging import get_logger

log = get_logger(__name__)

CBU_URL = "https://cbu.uz/uz/arkhiv-kursov-valyut/json/"


class RatesUnavailableError(Exception):
    pass


def parse_cbu(payload: Any) -> dict[str, tuple[Decimal, str]]:
    """``{"USD": (Decimal("12147.71"), "11.12.2026"), ...}``; bad rows are skipped."""
    if not isinstance(payload, list):
        raise RatesUnavailableError("unexpected answer")
    rates: dict[str, tuple[Decimal, str]] = {}
    for row in payload:
        if not isinstance(row, dict):
            continue
        code = str(row.get("Ccy") or "").strip().upper()
        try:
            rate = Decimal(str(row.get("Rate")))
            nominal = Decimal(str(row.get("Nominal") or "1"))
        except (InvalidOperation, ValueError):
            continue
        if len(code) != 3 or not rate.is_finite() or rate <= 0 or nominal <= 0:
            continue
        rates[code] = ((rate / nominal).quantize(Decimal("0.000001")), str(row.get("Date") or ""))
    if "USD" not in rates:
        raise RatesUnavailableError("no USD rate")
    return rates


async def fetch_cbu_rates(
    *, client: httpx.AsyncClient | None = None, url: str = CBU_URL
) -> dict[str, tuple[Decimal, str]]:
    owned = client is None
    http = client or httpx.AsyncClient(timeout=httpx.Timeout(15.0))
    try:
        response = await http.get(url, headers={"Accept": "application/json"})
        response.raise_for_status()
        return parse_cbu(response.json())
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("fx.fetch_failed", error=type(exc).__name__)
        raise RatesUnavailableError(type(exc).__name__) from exc
    finally:
        if owned:
            await http.aclose()
