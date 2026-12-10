"""Throw-away demo API for Mini App screenshots and manual UI checks.

Creates a temporary schema (``demo_<random>``) in the configured database, migrates and
seeds it, adds a registered demo user with a delivered order, a pending order, a review
and a support ticket, then serves the API on 127.0.0.1:<port>. A fake bot token signs the
demo initData, which is written to ``--init-data-file``. The schema is dropped on exit, so
application tables are never touched.

    uv run python scripts/demo_api.py --port 8031 --init-data-file /tmp/demo-init-data
"""

from __future__ import annotations

import argparse
import asyncio
import itertools
import json
import os
import secrets
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import fakeredis.aioredis
import httpx
import uvicorn
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import EditMessageText, GetMe, SendMessage, TelegramMethod
from aiogram.types import Chat, Message, User
from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from pro_service.api.app import create_app
from pro_service.core.config import Settings, get_settings
from pro_service.core.container import Container
from pro_service.core.i18n import get_translator
from pro_service.core.security import SecretBox, sign_init_data
from pro_service.db.uow import make_uow_factory
from pro_service.seed.seeder import seed
from pro_service.services.accounts import TelegramProfile
from pro_service.services.registry import Services
from pro_service.services.settings import SettingsService

DEMO_TOKEN = "100000:DEMO-token-not-a-real-bot"  # noqa: S105 - fake, signs local demo data only
DEMO_UID = 700_000_001


class _OfflineSession(BaseSession):
    """Answers every Bot API call locally: the demo never talks to Telegram."""

    async def make_request(
        self,
        bot: Bot,
        method: TelegramMethod[Any],
        timeout: int | None = None,  # noqa: ASYNC109
    ) -> Any:
        if isinstance(method, GetMe):
            return User(id=1, is_bot=True, first_name="Pro Service", username="pro_demo_bot")
        if isinstance(method, SendMessage | EditMessageText):
            return Message(
                message_id=next(self._ids),
                date=datetime.now(UTC),
                chat=Chat(id=int(method.chat_id or 0), type="private"),
                text=method.text,
            )
        return True

    async def close(self) -> None:
        return None

    async def stream_content(self, *args: Any, **kwargs: Any) -> Any:  # type: ignore[override]
        raise NotImplementedError

    _ids = itertools.count(1)


def init_data(uid: int, lang: str) -> str:
    fields = {
        "auth_date": str(int(time.time())),
        "query_id": "DEMO",
        "user": json.dumps(
            {"id": uid, "first_name": "Aziz", "username": "aziz_demo", "language_code": lang}
        ),
    }
    fields["hash"] = sign_init_data(fields, DEMO_TOKEN)
    return urlencode(fields)


async def populate(client: httpx.AsyncClient, services: Services, lang: str) -> None:
    await services.accounts.touch(TelegramProfile(id=DEMO_UID, first_name="Aziz"))
    await services.accounts.set_language(DEMO_UID, lang)
    await services.accounts.register(DEMO_UID, full_name="Aziz Karimov", phone="998901234567")
    h = {"Authorization": f"tma {init_data(DEMO_UID, lang)}"}

    async def buy(query: str, *, pay: bool) -> None:
        items = (await client.get("/api/v1/products", headers=h, params={"q": query})).json()
        order = (
            await client.post(
                "/api/v1/orders",
                headers=h,
                json={"product_id": items["items"][0]["id"], "auto_renew": pay},
            )
        ).json()
        if not pay:
            return
        order = (
            await client.post(
                f"/api/v1/orders/{order['id']}/pay", headers=h, json={"method": "payme"}
            )
        ).json()
        ext = order["payment"]["external_id"]
        await client.post(f"/api/v1/payments/demo/{ext}/confirm", headers=h)
        await client.post(
            "/api/v1/reviews",
            headers=h,
            json={"order_id": order["id"], "rating": 5, "text": "Tez va ishonchli, rahmat!"},
        )

    await buy("ChatGPT", pay=True)
    await buy("Canva", pay=True)
    await buy("Figma", pay=False)
    await client.post(
        "/api/v1/tickets/messages", headers=h, json={"text": "Salom! Obunani uzaytirsam bo'ladimi?"}
    )


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8031)
    parser.add_argument("--lang", default="uz", choices=["uz", "ru", "en"])
    parser.add_argument("--init-data-file", required=True)
    args = parser.parse_args()

    url = os.environ.get("TEST_DATABASE_URL") or get_settings().database_url.get_secret_value()
    fernet = Fernet.generate_key().decode()
    settings = Settings(
        bot_token=DEMO_TOKEN,
        database_url="postgresql+asyncpg://unused/unused",
        stock_encryption_key=fernet,
        super_admin_ids=str(DEMO_UID),
        _env_file=None,
    )
    schema = f"demo_{secrets.token_hex(4)}"
    admin = create_async_engine(url)
    async with admin.begin() as conn:
        await conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_async_engine(url, connect_args={"server_settings": {"search_path": schema}})
    try:
        cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
        cfg.attributes["url"] = url
        cfg.attributes["schema"] = schema
        await asyncio.to_thread(command.upgrade, cfg, "head")
        session_factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
        uow = make_uow_factory(session_factory)
        box = SecretBox(fernet)
        container = Container(
            settings=settings,
            engine=engine,
            session_factory=session_factory,
            uow=uow,
            redis=fakeredis.aioredis.FakeRedis(decode_responses=True),
            translator=get_translator(),
            secret_box=box,
            runtime=SettingsService(uow, ttl=0),
        )
        async with uow() as u:
            await seed(u, box)
        services = Services.build(container)
        bot = Bot(DEMO_TOKEN, session=_OfflineSession())
        app = create_app(settings, services=services, bot=bot)
        server = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=args.port, log_level="warning")
        )
        serve = asyncio.create_task(server.serve())
        while not server.started:  # noqa: ASYNC110 - uvicorn exposes no startup event
            await asyncio.sleep(0.05)
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{args.port}") as client:
            await populate(client, services, args.lang)
        await asyncio.to_thread(
            Path(args.init_data_file).write_text, init_data(DEMO_UID, args.lang)
        )
        print(f"demo api ready on 127.0.0.1:{args.port} (schema {schema})", flush=True)
        await serve
    finally:
        await engine.dispose()
        async with admin.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        await admin.dispose()


if __name__ == "__main__":
    asyncio.run(main())
