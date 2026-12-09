from datetime import UTC, datetime

import pytest

from pro_service.core.formatting import (
    ellipsize,
    format_amount,
    format_dt,
    format_duration,
    plural,
    progress_bar,
    stars,
)


@pytest.mark.parametrize(
    ("days", "lang", "expected"),
    [
        (30, "uz", "1 oy"),
        (180, "uz", "6 oy"),
        (365, "uz", "1 yil"),
        (90, "ru", "3 месяца"),
        (180, "ru", "6 месяцев"),
        (30, "ru", "1 месяц"),
        (365, "ru", "1 год"),
        (30, "en", "1 month"),
        (90, "en", "3 months"),
        (365, "en", "1 year"),
        (7, "en", "7 days"),
        (1, "en", "1 day"),
        (7, "uz", "7 kun"),
        (21, "ru", "21 день"),
        (730, "en", "2 years"),
    ],
)
def test_format_duration(days: int, lang: str, expected: str) -> None:
    assert format_duration(days, lang) == expected


def test_russian_plural() -> None:
    forms = ("балл", "балла", "баллов")
    assert [plural(n, forms, "ru") for n in (1, 2, 5, 11, 21, 22, 112)] == [
        "балл",
        "балла",
        "баллов",
        "баллов",
        "балл",
        "балла",
        "баллов",
    ]


def test_misc_formatting() -> None:
    assert format_amount(10_000_000) == "100 000"
    assert (
        format_dt(datetime(2026, 12, 9, 20, 0, tzinfo=UTC), "%d.%m.%Y %H:%M") == "10.12.2026 01:00"
    )
    assert format_dt(None, "%d") == "—"
    assert progress_bar(0.0) == "▰" * 10
    assert progress_bar(1.0) == "▱" * 10
    assert progress_bar(0.25, 4) == "▰▰▰▱"
    assert stars(4) == "★★★★☆"
    assert ellipsize("ChatGPT Plus shaxsiy", 10) == "ChatGPT P…"
    assert ellipsize("short", 10) == "short"
