"""Rendering kit for the bot: per-user UI context, buttons and edit-or-send.

Navigation rule: callback buttons **edit** the current message; a new message is sent
only for new events (delivery, notifications) or when editing is impossible.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters.callback_data import CallbackData
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    WebAppInfo,
)

from pro_service.core.config import Settings
from pro_service.core.emoji import EmojiRegistry
from pro_service.core.formatting import format_amount, format_dt, format_duration, format_money
from pro_service.core.i18n import Translator, pick
from pro_service.core.logging import get_logger
from pro_service.services.settings import RuntimeSettings

log = get_logger(__name__)

Markup = InlineKeyboardMarkup | ReplyKeyboardMarkup | None
Rows = list[list[InlineKeyboardButton]]

_TG_EMOJI_RE = re.compile(r'<tg-emoji emoji-id="[^"]*">(.*?)</tg-emoji>', re.DOTALL)


@dataclass(frozen=True, slots=True)
class UI:
    """Everything needed to render text for one user."""

    lang: str
    tr: Translator
    emoji: EmojiRegistry
    runtime: RuntimeSettings
    settings: Settings

    # ---- text
    def t(self, key: str, /, **params: Any) -> str:
        return self.tr.t(key, self.lang, **params)

    def e(self, key: str) -> str:
        return self.emoji.html(key)

    def pick(self, value: dict[str, str] | None) -> str:
        return pick(value, self.lang)

    def money(self, tiyin: int) -> str:
        return format_money(tiyin, self.t("common.currency"))

    def amount(self, tiyin: int) -> str:
        return format_amount(tiyin)

    def duration(self, days: int) -> str:
        return format_duration(days, self.lang)

    def date(self, dt: datetime | None) -> str:
        return format_dt(dt, self.t("common.date_format"))

    def when(self, dt: datetime | None) -> str:
        return format_dt(dt, self.t("common.datetime_format"))

    def time(self, dt: datetime | None) -> str:
        return format_dt(dt, self.t("common.time_format"))

    @property
    def brand(self) -> str:
        return self.runtime.brand_name

    @property
    def miniapp(self) -> bool:
        return self.settings.miniapp_enabled and self.settings.public_base_url.startswith("https")

    def webapp_url(self, path: str = "") -> str:
        return f"{self.settings.public_base_url}{path}"

    # ---- buttons
    def _label(self, text: str, icon: str | None, custom_id: str | None) -> tuple[str, str | None]:
        if icon is None and custom_id is None:
            return text, None
        cid = custom_id if custom_id is not None else self.emoji.custom_id(icon or "")
        if cid:
            return text, cid
        fallback = self.emoji.fallback(icon) if icon else ""
        return (f"{fallback} {text}" if fallback else text), None

    def btn(
        self,
        text: str,
        cb: CallbackData | str | None = None,
        *,
        icon: str | None = None,
        url: str | None = None,
        web_app: str | None = None,
        style: str | None = None,
        custom_emoji_id: str | None = None,
        fallback_emoji: str | None = None,
    ) -> InlineKeyboardButton:
        if custom_emoji_id is not None or fallback_emoji is not None:
            cid = self.emoji.entity_custom_id(custom_emoji_id)
            label, icon_id = (text, cid) if cid else (f"{fallback_emoji} {text}".strip(), None)
        else:
            label, icon_id = self._label(text, icon, None)
        kwargs: dict[str, Any] = {"text": label}
        if icon_id:
            kwargs["icon_custom_emoji_id"] = icon_id
        if style:
            kwargs["style"] = style
        if web_app:
            kwargs["web_app"] = WebAppInfo(url=web_app)
        elif url:
            kwargs["url"] = url
        else:
            kwargs["callback_data"] = cb.pack() if isinstance(cb, CallbackData) else (cb or "noop")
        return InlineKeyboardButton(**kwargs)

    def reply_btn(
        self,
        text: str,
        *,
        icon: str | None = None,
        web_app: str | None = None,
        style: str | None = None,
    ) -> KeyboardButton:
        label, icon_id = self._label(text, icon, None)
        kwargs: dict[str, Any] = {"text": label}
        if icon_id:
            kwargs["icon_custom_emoji_id"] = icon_id
        if style:
            kwargs["style"] = style
        if web_app:
            kwargs["web_app"] = WebAppInfo(url=web_app)
        return KeyboardButton(**kwargs)

    def back(self, cb: CallbackData | str) -> InlineKeyboardButton:
        return self.btn(self.t("common.back"), cb, icon="nav.back")

    def home(self) -> InlineKeyboardButton:
        from pro_service.bot.callbacks import Menu

        return self.btn(self.t("common.home"), Menu(to="home"), icon="nav.home")

    def nav_row(self, back: CallbackData | str | None) -> list[InlineKeyboardButton]:
        row = [self.back(back)] if back is not None else []
        row.append(self.home())
        return row

    def pager(self, page: int, pages: int, make: Any) -> list[InlineKeyboardButton]:
        """``◀︎ 2/5 ▶︎`` row; ``make(page)`` builds the callback for a page."""
        if pages <= 1:
            return []
        row = []
        if page > 1:
            row.append(self.btn("◀️", make(page - 1)))
        row.append(self.btn(self.t("common.page", page=page, pages=pages), "noop"))
        if page < pages:
            row.append(self.btn("▶️", make(page + 1)))
        return row


def kb(rows: Sequence[Sequence[InlineKeyboardButton]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[list(r) for r in rows if r])


# --------------------------------------------------------------------------- sending


def strip_custom_emoji(text: str, markup: Markup) -> tuple[str, Markup]:
    """Fallback rendering without custom emoji (text tags and button icons)."""
    clean = _TG_EMOJI_RE.sub(r"\1", text)
    if isinstance(markup, InlineKeyboardMarkup):
        markup = InlineKeyboardMarkup(
            inline_keyboard=[
                [b.model_copy(update={"icon_custom_emoji_id": None}) for b in row]
                for row in markup.inline_keyboard
            ]
        )
    elif isinstance(markup, ReplyKeyboardMarkup):
        markup = markup.model_copy(
            update={
                "keyboard": [
                    [b.model_copy(update={"icon_custom_emoji_id": None}) for b in row]
                    for row in markup.keyboard
                ]
            }
        )
    return clean, markup


def _is_emoji_error(exc: TelegramBadRequest) -> bool:
    msg = exc.message.lower()
    return "emoji" in msg or "document_invalid" in msg


def _uses_custom_emoji(text: str, markup: Markup) -> bool:
    if "<tg-emoji" in text:
        return True
    if isinstance(markup, InlineKeyboardMarkup):
        return any(b.icon_custom_emoji_id for row in markup.inline_keyboard for b in row)
    if isinstance(markup, ReplyKeyboardMarkup):
        return any(b.icon_custom_emoji_id for row in markup.keyboard for b in row)
    return False


class EmojiFallback:
    """Called when Telegram rejects custom emoji.

    Each rejected message is re-sent without custom emoji right away. Only repeated
    rejections in a row (the bot lost the right to use them) switch custom emoji off
    globally, so one mistyped id in the admin panel can't disable them for everyone
    (ADR-0004, ADR-0011).
    """

    callback: Any = None
    threshold = 3
    _strikes = 0

    @classmethod
    def success(cls) -> None:
        cls._strikes = 0

    @classmethod
    async def trigger(cls) -> None:
        cls._strikes += 1
        if cls._strikes < cls.threshold:
            return
        cls._strikes = 0
        if cls.callback is not None:
            try:
                await cls.callback()
            except Exception:  # pragma: no cover - best effort
                log.exception("emoji.fallback_failed")


async def send(bot: Bot, chat_id: int, text: str, markup: Markup = None, **kwargs: Any) -> Message:
    try:
        message = await bot.send_message(chat_id, text, reply_markup=markup, **kwargs)
        if _uses_custom_emoji(text, markup):
            EmojiFallback.success()
        return message
    except TelegramBadRequest as exc:
        if _uses_custom_emoji(text, markup) and _is_emoji_error(exc):
            log.warning("emoji.custom_rejected", error=exc.message)
            await EmojiFallback.trigger()
            text, markup = strip_custom_emoji(text, markup)
            return await bot.send_message(chat_id, text, reply_markup=markup, **kwargs)
        raise


async def show(
    event: Message | CallbackQuery, text: str, markup: InlineKeyboardMarkup | None
) -> Message:
    """Render a navigation screen: edit in place for callbacks, send otherwise."""
    if isinstance(event, CallbackQuery) and isinstance(event.message, Message):
        message = event.message
        if message.text is not None:
            try:
                result = await message.edit_text(text, reply_markup=markup)
                return result if isinstance(result, Message) else message
            except TelegramBadRequest as exc:
                if "not modified" in exc.message:
                    return message
                if _uses_custom_emoji(text, markup) and _is_emoji_error(exc):
                    await EmojiFallback.trigger()
                    clean, clean_markup = strip_custom_emoji(text, markup)
                    assert clean_markup is None or isinstance(clean_markup, InlineKeyboardMarkup)
                    return await show(event, clean, clean_markup)
                log.debug("show.edit_failed", error=exc.message)
        elif message.caption is not None or message.photo:
            # A media message can't become a text screen; never delete it, send a new one.
            log.debug("show.media_message")
        # Not editable (too old, media, deleted by the user): a new message, old one stays.
        assert event.bot is not None
        return await send(event.bot, message.chat.id, text, markup)
    assert isinstance(event, Message)
    assert event.bot is not None
    return await send(event.bot, event.chat.id, text, markup)
