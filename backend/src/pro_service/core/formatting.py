"""Locale-aware formatting for durations, money, dates and small UI glyphs."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from pro_service.domain.values import Money

TZ = ZoneInfo("Asia/Tashkent")

_UNITS = {
    # lang: (day, month, year) forms: uz/en need 1 vs many; ru uses one/few/many.
    "uz": (("kun",), ("oy",), ("yil",)),
    "en": (("day", "days"), ("month", "months"), ("year", "years")),
    "ru": (("день", "дня", "дней"), ("месяц", "месяца", "месяцев"), ("год", "года", "лет")),
}


def plural(n: int, forms: tuple[str, ...], lang: str) -> str:
    if len(forms) == 1:
        return forms[0]
    if lang == "ru" and len(forms) == 3:
        n10, n100 = n % 10, n % 100
        if n10 == 1 and n100 != 11:
            return forms[0]
        if 2 <= n10 <= 4 and not 12 <= n100 <= 14:
            return forms[1]
        return forms[2]
    return forms[0] if n == 1 else forms[-1]


def format_duration(days: int, lang: str) -> str:
    """30 → ``1 oy`` / ``1 месяц`` / ``1 month``; 365 → ``1 yil``; 7 → ``7 kun``."""
    day, month, year = _UNITS.get(lang, _UNITS["en"])
    if days % 365 == 0 or days in (360, 366):
        n = max(1, round(days / 365))
        return f"{n} {plural(n, year, lang)}"
    if days >= 28 and (days % 30 == 0 or days in (28, 31)):
        n = max(1, round(days / 30))
        return f"{n} {plural(n, month, lang)}"
    return f"{days} {plural(days, day, lang)}"


def format_days(days: int, lang: str) -> str:
    day = _UNITS.get(lang, _UNITS["en"])[0]
    return f"{days} {plural(days, day, lang)}"


def format_money(tiyin: int, currency: str) -> str:
    return Money(tiyin).format(currency)


def format_amount(tiyin: int) -> str:
    """Compact amount without currency, for buttons: ``100 000``."""
    return Money(tiyin).format("")


def local(dt: datetime) -> datetime:
    return dt.astimezone(TZ)


def format_dt(dt: datetime | None, fmt: str) -> str:
    return local(dt).strftime(fmt) if dt else "—"


def progress_bar(fraction: float, width: int = 10) -> str:
    """``▰▰▰▱▱▱▱▱▱▱`` showing how much of the period is *left*."""
    left = max(0.0, min(1.0, 1 - fraction))
    filled = round(left * width)
    return "▰" * filled + "▱" * (width - filled)


def stars(rating: int) -> str:
    rating = max(0, min(5, rating))
    return "★" * rating + "☆" * (5 - rating)


def ellipsize(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: max(1, limit - 1)].rstrip() + "…"
