"""Main menu (reply keyboard), hub screen, language and channel gate."""

from __future__ import annotations

from collections.abc import Sequence

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from pro_service.bot.callbacks import Lang, Menu
from pro_service.bot.ui import UI, kb
from pro_service.db.models import RequiredChannel
from pro_service.domain.enums import Language

# (menu key, emoji key, callback target)
MENU_ITEMS: tuple[tuple[str, str, str], ...] = (
    ("subscriptions", "menu.subscriptions", "catalog"),
    ("history", "menu.history", "history"),
    ("profile", "menu.profile", "profile"),
    ("expiry", "menu.expiry", "subs"),
    ("reviews", "menu.reviews", "reviews"),
    ("contest", "menu.contest", "contest"),
    ("rating", "menu.rating", "rating"),
    ("support", "menu.support", "support"),
    ("language", "menu.language", "lang"),
)

# Reply keyboard: plain labels with fixed, ordinary emoji (never styled, never custom
# emoji), so it looks the same in every client and matches what users type back.
MENU_EMOJI: dict[str, str] = {
    "subscriptions": "🛍",
    "history": "🧾",
    "profile": "👤",
    "expiry": "⏳",
    "reviews": "⭐️",
    "contest": "🏆",
    "rating": "📊",
    "language": "🌐",
    "support": "💬",
}
MENU_LAYOUT: tuple[tuple[str, ...], ...] = (
    ("subscriptions",),
    ("history", "profile"),
    ("expiry",),
    ("reviews", "contest"),
    ("rating", "language"),
    ("support",),
)

LANG_LABELS = {Language.UZ: "🇺🇿 O'zbekcha", Language.RU: "🇷🇺 Русский", Language.EN: "🇬🇧 English"}


def menu_label(ui: UI, key: str) -> str:
    return f"{MENU_EMOJI[key]} {ui.t(f'menu.{key}')}"


def main_keyboard(ui: UI) -> ReplyKeyboardMarkup:
    rows = [[KeyboardButton(text=menu_label(ui, key)) for key in row] for row in MENU_LAYOUT]
    return ReplyKeyboardMarkup(
        keyboard=rows,
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder=ui.t("menu.placeholder"),
    )


def welcome_text(ui: UI) -> str:
    return ui.t(
        "menu.welcome",
        icon=ui.e("misc.wave"),
        brand=ui.brand,
        text=ui.runtime.text("welcome_text", ui.lang),
    )


def start_text(ui: UI) -> str:
    """/start greeting; points to the «menu button» that opens the Mini App."""
    text = welcome_text(ui)
    if ui.miniapp:
        text += "\n\n" + ui.t(
            "menu.shop_hint", icon=ui.e("menu.subscriptions"), button=ui.brand[:16] or "Shop"
        )
    return text


def shop_button(ui: UI) -> InlineKeyboardButton:
    return ui.btn(
        ui.t("menu.webapp"),
        web_app=ui.webapp_url(),
        style="success",
        custom_emoji_id=ui.emoji.custom_id("menu.webapp") or None,
        fallback_emoji="🛍",
    )


def hub(ui: UI) -> tuple[str, InlineKeyboardMarkup]:
    """Inline version of the main menu, used by every «Home» button (edits in place)."""
    buttons = [
        ui.btn(
            ui.t(f"menu.{key}"),
            Menu(to=target),
            icon=icon,
            style="primary",
        )
        for key, icon, target in MENU_ITEMS
    ]
    rows = [buttons[:1], *[buttons[i : i + 2] for i in range(1, len(buttons), 2)]]
    if ui.miniapp:
        rows.insert(0, [shop_button(ui)])
    return welcome_text(ui), kb(rows)


def language_picker(ui: UI) -> tuple[str, InlineKeyboardMarkup]:
    rows = [
        [ui.btn(label + (" ✓" if lang.value == ui.lang else ""), Lang(code=lang.value))]
        for lang, label in LANG_LABELS.items()
    ]
    return ui.t("lang.prompt"), kb(rows)


def channel_gate(ui: UI, channels: Sequence[RequiredChannel]) -> tuple[str, InlineKeyboardMarkup]:
    rows = [
        [
            ui.btn(
                ui.t("channels.join", title=c.title),
                url=c.invite_url,
                icon="misc.channel",
                style="primary",
            )
        ]
        for c in channels
    ]
    rows.append([ui.btn(ui.t("channels.check"), Menu(to="chk"), style="success")])
    return ui.t("channels.text", icon=ui.e("misc.channel")), kb(rows)


def menu_lookup(ui_by_lang: Sequence[UI]) -> dict[str, str]:
    """Reply-keyboard text (any language, with or without emoji) → callback target."""
    lookup: dict[str, str] = {}
    for ui in ui_by_lang:
        for key, icon, target in MENU_ITEMS:
            label = ui.t(f"menu.{key}")
            lookup[label] = target
            lookup[menu_label(ui, key)] = target
            lookup[f"{ui.emoji.fallback(icon)} {label}"] = target
            lookup[f"{MENU_EMOJI[key].rstrip(chr(0xFE0F))} {label}"] = target
    return lookup
