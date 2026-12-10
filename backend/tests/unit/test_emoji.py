from __future__ import annotations

from collections.abc import Iterator

import pytest
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from pro_service.bot.ui import EmojiFallback, strip_custom_emoji
from pro_service.core.emoji import DEFAULT_EMOJI, PACK_IDS, EmojiRegistry


def test_every_pack_id_maps_to_a_known_key() -> None:
    assert set(PACK_IDS) <= set(DEFAULT_EMOJI)
    for key, custom_id in PACK_IDS.items():
        assert custom_id.isdigit(), key
        assert DEFAULT_EMOJI[key].custom_emoji_id == custom_id


def test_registry_renders_custom_emoji_only_when_enabled() -> None:
    key = next(iter(PACK_IDS))
    off = EmojiRegistry()
    assert off.html(key) == DEFAULT_EMOJI[key].fallback
    assert off.custom_id(key) is None
    on = EmojiRegistry(custom_enabled=True)
    assert on.html(key).startswith(f'<tg-emoji emoji-id="{PACK_IDS[key]}">')
    assert on.custom_html(None, "x") == "x"
    assert on.entity_custom_id("") is None


def test_override_keeps_verified_id_when_empty() -> None:
    key = next(iter(PACK_IDS))
    reg = EmojiRegistry({key: (None, "🔥"), "custom.new": ("123", "")}, custom_enabled=True)
    assert reg.fallback(key) == "🔥"
    assert reg.custom_id(key) == PACK_IDS[key]
    assert reg.fallback("custom.new") == "•"
    assert reg.custom_id("custom.new") == "123"
    assert reg.fallback("missing") == "" and reg.html("missing") == ""


def test_strip_custom_emoji_removes_tags_and_icons() -> None:
    markup = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Go", callback_data="x", icon_custom_emoji_id="1")]
        ]
    )
    text, clean = strip_custom_emoji('Hi <tg-emoji emoji-id="1">👋</tg-emoji>!', markup)
    assert text == "Hi 👋!"
    assert isinstance(clean, InlineKeyboardMarkup)
    assert clean.inline_keyboard[0][0].icon_custom_emoji_id is None


@pytest.fixture
def fallback_calls() -> Iterator[list[int]]:
    calls: list[int] = []

    async def disable() -> None:
        calls.append(1)

    previous = EmojiFallback.callback
    EmojiFallback.callback = disable
    EmojiFallback.success()
    yield calls
    EmojiFallback.callback = previous
    EmojiFallback.success()


async def test_fallback_disables_only_after_repeated_rejections(fallback_calls: list[int]) -> None:
    for _ in range(EmojiFallback.threshold - 1):
        await EmojiFallback.trigger()
    assert fallback_calls == []
    EmojiFallback.success()  # a delivered message resets the streak
    for _ in range(EmojiFallback.threshold - 1):
        await EmojiFallback.trigger()
    assert fallback_calls == []
    await EmojiFallback.trigger()
    assert fallback_calls == [1]
