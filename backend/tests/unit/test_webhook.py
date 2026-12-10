"""Webhook mode: settings validation, the aiohttp receiver and the status helper."""

from __future__ import annotations

from typing import Any

import pytest
from aiogram import Bot, Dispatcher
from aiohttp.test_utils import TestClient, TestServer
from pydantic import ValidationError

from pro_service.bot.app import build_webhook_app
from pro_service.cli import mask_webhook_url
from pro_service.core.config import BotMode, Settings

PATH_SECRET = "p" * 32
TOKEN_SECRET = "Tok3n_secret-" + "x" * 20


def _settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "bot_token": "123456:test-token",
        "database_url": "postgresql+asyncpg://u:p@127.0.0.1/db",
        "stock_encryption_key": "k" * 44,
        "bot_mode": BotMode.WEBHOOK,
        "public_base_url": "https://shop.example.com/",
        "webhook_path_secret": PATH_SECRET,
        "webhook_secret_token": TOKEN_SECRET,
    }
    values.update(overrides)
    return Settings(**values, _env_file=None)


def test_webhook_url_is_built_from_the_public_base_url() -> None:
    settings = _settings()
    assert settings.webhook_path == f"/tg-{PATH_SECRET}"
    assert settings.webhook_url == f"https://shop.example.com/tg-{PATH_SECRET}"


@pytest.mark.parametrize(
    "overrides",
    [
        {"public_base_url": "http://shop.example.com"},
        {"webhook_path_secret": "change-me"},
        {"webhook_secret_token": "short"},
        {"webhook_secret_token": "has spaces in it, not allowed"},
    ],
)
def test_webhook_mode_refuses_unsafe_settings(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        _settings(**overrides)


def test_polling_mode_keeps_development_defaults() -> None:
    settings = _settings(
        bot_mode=BotMode.POLLING,
        public_base_url="http://localhost:5173",
        webhook_path_secret="change-me",
        webhook_secret_token="change-me",
    )
    assert settings.bot_mode is BotMode.POLLING


def test_mask_webhook_url_hides_the_secret_path() -> None:
    url = f"https://shop.example.com/tg-{PATH_SECRET}"
    assert mask_webhook_url(url) == "https://shop.example.com/tg-pp***"
    assert PATH_SECRET not in mask_webhook_url(url)
    assert mask_webhook_url("") == ""


async def test_receiver_checks_the_secret_header() -> None:
    settings = _settings()
    bot = Bot(settings.bot_token.get_secret_value())
    seen: list[int] = []
    dp = Dispatcher()

    @dp.message()
    async def record(message: Any) -> None:
        seen.append(message.message_id)

    update = {
        "update_id": 1,
        "message": {
            "message_id": 7,
            "date": 0,
            "chat": {"id": 42, "type": "private"},
            "from": {"id": 42, "is_bot": False, "first_name": "A"},
            "text": "hi",
        },
    }
    async with TestClient(TestServer(build_webhook_app(bot, dp, settings))) as client:
        health = await client.get("/health")
        assert health.status == 200
        assert (await health.json())["status"] == "ok"

        no_header = await client.post(settings.webhook_path, json=update)
        assert no_header.status == 401
        wrong = await client.post(
            settings.webhook_path,
            json=update,
            headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"},
        )
        assert wrong.status == 401
        other_path = await client.post(
            "/tg-guess",
            json=update,
            headers={"X-Telegram-Bot-Api-Secret-Token": TOKEN_SECRET},
        )
        assert other_path.status == 404
        assert seen == []

        ok = await client.post(
            settings.webhook_path,
            json=update,
            headers={"X-Telegram-Bot-Api-Secret-Token": TOKEN_SECRET},
        )
        assert ok.status == 200
    assert seen == [7]
    await bot.session.close()
