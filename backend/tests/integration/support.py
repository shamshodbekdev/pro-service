"""Shared test helpers: a recording Telegram Bot API session."""

from __future__ import annotations

import itertools
from datetime import UTC, datetime
from html.parser import HTMLParser
from typing import Any

from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import (
    EditMessageText,
    GetChatMember,
    GetMe,
    SendMessage,
    SendPhoto,
    TelegramMethod,
)
from aiogram.types import (
    Chat,
    ChatMemberLeft,
    ChatMemberMember,
    InlineKeyboardMarkup,
    Message,
    User,
)

ALLOWED_TAGS = {"b", "i", "u", "s", "code", "pre", "a", "tg-emoji", "blockquote", "tg-spoiler"}
ADMIN_ID = 1352529899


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


class RecordingSession(BaseSession):
    def __init__(self) -> None:
        super().__init__()
        self.requests: list[TelegramMethod[Any]] = []
        self.ids = itertools.count(1000)
        self.member_status = "member"

    async def make_request(
        self,
        bot: Bot,
        method: TelegramMethod[Any],
        timeout: int | None = None,  # noqa: ASYNC109
    ) -> Any:
        self.requests.append(method)
        now = datetime.now(UTC)
        if isinstance(method, SendMessage | EditMessageText | SendPhoto):
            text = getattr(method, "text", None) or getattr(method, "caption", None) or ""
            check_html(text)
            markup = method.reply_markup
            if isinstance(markup, InlineKeyboardMarkup):
                for row in markup.inline_keyboard:
                    for button in row:
                        assert button.text.strip(), "empty button label"
                        if button.callback_data:
                            assert len(button.callback_data.encode()) <= 64, button.callback_data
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

    async def stream_content(self, *args: Any, **kwargs: Any) -> Any:  # pragma: no cover
        raise NotImplementedError

    def texts(self) -> list[str]:
        out = []
        for r in self.requests:
            if isinstance(r, SendMessage | EditMessageText):
                out.append(r.text)
            elif isinstance(r, SendPhoto):
                out.append(r.caption or "")
        return out

    def last_markup(self) -> InlineKeyboardMarkup:
        for r in reversed(self.requests):
            if isinstance(r, SendMessage | EditMessageText) and isinstance(
                r.reply_markup, InlineKeyboardMarkup
            ):
                return r.reply_markup
        raise AssertionError("no inline keyboard sent")

    def sent_to(self, chat_id: int) -> list[SendMessage | SendPhoto]:
        return [
            r
            for r in self.requests
            if isinstance(r, SendMessage | SendPhoto) and int(r.chat_id) == chat_id
        ]
