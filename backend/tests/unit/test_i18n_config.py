import pytest

from pro_service.core.config import Settings
from pro_service.core.emoji import EmojiRegistry
from pro_service.core.i18n import Translator, get_translator, pick
from pro_service.domain.enums import Language


def test_all_languages_have_identical_keys() -> None:
    tr = get_translator()
    base = tr.keys("uz")
    assert base, "uz catalog is empty"
    for lang in ("ru", "en"):
        assert tr.keys(lang) == base, f"{lang}: {sorted(tr.keys(lang) ^ base)}"


def test_placeholders_match_across_languages() -> None:
    import string

    tr = get_translator()
    fmt = string.Formatter()
    for key in tr.keys("uz"):
        names = {n for _, n, _, _ in fmt.parse(tr.t(key, "uz")) if n}
        for lang in ("ru", "en"):
            other = {n for _, n, _, _ in fmt.parse(tr.t(key, lang)) if n}
            assert names == other, f"{key} placeholders differ in {lang}"


def test_translator_fallbacks() -> None:
    tr = Translator({"uz": {"a": "Salom {name}"}, "ru": {}}, default="uz")
    assert tr.t("a", "ru", name="Ann") == "Salom Ann"
    assert tr.t("missing", "ru") == "missing"
    assert tr.t("a", "uz") == "Salom {name}"
    assert tr.t("a", "uz", other=1) == "Salom {name}"


def test_pick_multilingual() -> None:
    assert pick({"uz": "A", "ru": "Б"}, "ru") == "Б"
    assert pick({"uz": "A", "ru": ""}, "ru") == "A"
    assert pick({"en": "E"}, "ru") == "E"
    assert pick(None, "uz") == ""


def test_language_parse() -> None:
    assert Language.parse("ru-RU") is Language.RU
    assert Language.parse("de") is Language.UZ
    assert Language.parse(None, Language.EN) is Language.EN


def test_settings_parse_admin_ids(settings: Settings) -> None:
    assert settings.super_admin_ids == [1352529899, 6586600123]
    assert settings.bot_id == 123456
    assert settings.webhook_path.startswith("/tg-")
    assert "TEST-token" not in repr(settings)


@pytest.mark.parametrize("enabled", [True, False])
def test_emoji_registry_fallback(enabled: bool) -> None:
    reg = EmojiRegistry({"shop.buy": ("5368324170671202286", "🛒")}, custom_enabled=enabled)
    if enabled:
        assert reg.html("shop.buy") == '<tg-emoji emoji-id="5368324170671202286">🛒</tg-emoji>'
        assert reg.custom_id("shop.buy") == "5368324170671202286"
    else:
        assert reg.html("shop.buy") == "🛒"
        assert reg.custom_id("shop.buy") is None
    assert reg.html("unknown.key") == ""
    assert reg.custom_html(None, "⭐") == "⭐"
