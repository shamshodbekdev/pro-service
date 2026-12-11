"""Shared test helpers: a recording Telegram Bot API session."""

from __future__ import annotations

import itertools
import re
from datetime import UTC, datetime
from html.parser import HTMLParser
from typing import Any

from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import (
    AnswerCallbackQuery,
    DeleteMessage,
    DeleteMessages,
    EditMessageCaption,
    EditMessageReplyMarkup,
    EditMessageText,
    GetChatMember,
    GetFile,
    GetMe,
    SendDocument,
    SendMessage,
    SendPhoto,
    TelegramMethod,
)
from aiogram.types import (
    Chat,
    ChatMemberLeft,
    ChatMemberMember,
    File,
    InlineKeyboardMarkup,
    Message,
    ReplyKeyboardMarkup,
    User,
)

ALLOWED_TAGS = {"b", "i", "u", "s", "code", "pre", "a", "tg-emoji", "blockquote", "tg-spoiler"}
ADMIN_ID = 1352529899
# Smallest valid JPEG header: enough for the receipt type sniffing.
JPEG_BYTES = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01" + b"\x00" * 64


class TelegramHTML(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        assert tag in ALLOWED_TAGS, f"unsupported tag <{tag}>"
        self.stack.append(tag)

    def handle_endtag(self, tag: str) -> None:
        assert self.stack and self.stack[-1] == tag, f"unbalanced </{tag}>"
        self.stack.pop()


def check_html(text: str) -> None:
    parser = TelegramHTML()
    parser.feed(text)
    parser.close()
    assert not parser.stack, f"unclosed tags {parser.stack} in {text!r}"


TG_EMOJI = re.compile(r'<tg-emoji emoji-id="\d+">(.*?)</tg-emoji>')


class RecordingSession(BaseSession):
    def __init__(self) -> None:
        super().__init__()
        self.requests: list[TelegramMethod[Any]] = []
        self.ids = itertools.count(1000)
        self.member_status = "member"
        # Kept separately: tests may clear ``requests`` midway.
        self.answered_ids: set[str] = set()
        self.deleted: list[TelegramMethod[Any]] = []
        self.file_bytes = JPEG_BYTES

    async def make_request(
        self,
        bot: Bot,
        method: TelegramMethod[Any],
        timeout: int | None = None,  # noqa: ASYNC109
    ) -> Any:
        self.requests.append(method)
        if isinstance(method, AnswerCallbackQuery):
            self.answered_ids.add(method.callback_query_id)
        if isinstance(method, DeleteMessage | DeleteMessages):
            self.deleted.append(method)
        now = datetime.now(UTC)
        if isinstance(method, GetFile):
            return File(
                file_id=method.file_id,
                file_unique_id=f"u-{method.file_id}",
                file_size=len(self.file_bytes),
                file_path=f"photos/{method.file_id}.jpg",
            )
        if isinstance(method, EditMessageCaption):
            check_html(method.caption or "")
        if isinstance(method, SendMessage | EditMessageText | SendPhoto | SendDocument):
            text = getattr(method, "text", None) or getattr(method, "caption", None) or ""
            check_html(text)
            markup = method.reply_markup
            if isinstance(markup, InlineKeyboardMarkup):
                for row in markup.inline_keyboard:
                    for button in row:
                        assert button.text.strip(), "empty button label"
                        assert button.style in (None, "primary", "success", "danger"), button
                        if button.text.startswith(("⬅", "◀")):
                            assert button.style is None, f"back buttons are unstyled: {button}"
                        if button.callback_data:
                            assert len(button.callback_data.encode()) <= 64, button.callback_data
            if isinstance(markup, ReplyKeyboardMarkup):
                for row in markup.keyboard:
                    for button in row:
                        assert button.style is None, f"reply keyboard must be plain: {button}"
                        assert button.icon_custom_emoji_id is None, button
            chat_id = int(getattr(method, "chat_id", 0) or 0)
            mid = getattr(method, "message_id", None) or next(self.ids)
            return Message(
                message_id=mid, date=now, chat=Chat(id=chat_id, type="private"), text=text
            )
        if isinstance(method, GetMe):
            return User(id=42, is_bot=True, first_name="Pro", username="pro_test_bot")
        if isinstance(method, GetChatMember):
            user = User(id=method.user_id, is_bot=False, first_name="x")
            if self.member_status == "left":
                return ChatMemberLeft(user=user)
            return ChatMemberMember(user=user)
        return True

    async def close(self) -> None:
        return None

    async def stream_content(self, *args: Any, **kwargs: Any) -> Any:
        yield self.file_bytes

    def reset(self) -> None:
        self.requests.clear()
        self.answered_ids.clear()
        self.deleted.clear()

    def texts(self, *, raw: bool = False) -> list[str]:
        """Message texts; custom emoji tags are reduced to their fallback unless ``raw``."""
        out = []
        for r in self.requests:
            if isinstance(r, SendMessage | EditMessageText):
                out.append(r.text)
            elif isinstance(r, SendPhoto | SendDocument):
                out.append(r.caption or "")
        return out if raw else [TG_EMOJI.sub(r"\1", t) for t in out]

    def last_markup(self) -> InlineKeyboardMarkup:
        for r in reversed(self.requests):
            if isinstance(
                r, SendMessage | EditMessageText | EditMessageReplyMarkup | SendPhoto
            ) and isinstance(r.reply_markup, InlineKeyboardMarkup):
                return r.reply_markup
        raise AssertionError("no inline keyboard sent")

    def sent_to(self, chat_id: int) -> list[SendMessage | SendPhoto | SendDocument]:
        return [
            r
            for r in self.requests
            if isinstance(r, SendMessage | SendPhoto | SendDocument) and int(r.chat_id) == chat_id
        ]
