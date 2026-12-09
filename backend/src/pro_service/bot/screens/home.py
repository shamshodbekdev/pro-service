"""Main menu (reply keyboard), hub screen, language and channel gate."""

from __future__ import annotations

from collections.abc import Sequence

from aiogram.types import InlineKeyboardMarkup, ReplyKeyboardMarkup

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

LANG_LABELS = {Language.UZ: "🇺🇿 O'zbekcha", Language.RU: "🇷🇺 Русский", Language.EN: "🇬🇧 English"}


def main_keyboard(ui: UI) -> ReplyKeyboardMarkup:
    buttons = [
        ui.reply_btn(
            ui.t(f"menu.{key}"), icon=icon, style="primary" if key == "subscriptions" else None
        )
        for key, icon, _ in MENU_ITEMS
    ]
    rows = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]
    if ui.miniapp:
        rows[-1].append(
            ui.reply_btn(ui.t("menu.webapp"), icon="menu.webapp", web_app=ui.webapp_url())
        )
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


def hub(ui: UI) -> tuple[str, InlineKeyboardMarkup]:
    """Inline version of the main menu, used by every «Home» button (edits in place)."""
    buttons = [
        ui.btn(
            ui.t(f"menu.{key}"),
            Menu(to=target),
            icon=icon,
            style="primary" if key == "subscriptions" else None,
        )
        for key, icon, target in MENU_ITEMS
    ]
    rows = [buttons[:1], *[buttons[i : i + 2] for i in range(1, len(buttons), 2)]]
    if ui.miniapp:
        rows.append(
            [
                ui.btn(
                    ui.t("menu.webapp"),
                    icon="menu.webapp",
                    web_app=ui.webapp_url(),
                    style="success",
                )
            ]
        )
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
            lookup[f"{ui.emoji.fallback(icon)} {label}"] = target
    return lookup
