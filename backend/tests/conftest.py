"""Shared fixtures.

Integration tests run against a real PostgreSQL inside a throw-away schema
(``test_<random>``) so they never touch application tables, even when pointed at the
same database. Set ``TEST_DATABASE_URL`` to use a dedicated database (CI does).
"""

from __future__ import annotations

import os
import secrets
from collections.abc import AsyncIterator

import pytest
from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from pro_service.core.config import Settings
from pro_service.core.security import SecretBox
from pro_service.db.uow import UowFactory, make_uow_factory

TEST_BOT_TOKEN = "123456:TEST-token-for-unit-tests"
FERNET_KEY = Fernet.generate_key().decode()


def _database_url() -> str | None:
    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        return url
    try:
        from pro_service.core.config import get_settings

        return get_settings().database_url.get_secret_value()
    except Exception:
        return None


@pytest.fixture(scope="session")
def settings(tmp_path_factory: pytest.TempPathFactory) -> Settings:
    return Settings(
        media_dir=tmp_path_factory.mktemp("media"),  # never the real folders
        receipt_dir=tmp_path_factory.mktemp("receipts"),
        bot_token=TEST_BOT_TOKEN,  # type: ignore[arg-type]
        database_url="postgresql+asyncpg://unused/unused",  # type: ignore[arg-type]
        stock_encryption_key=FERNET_KEY,  # type: ignore[arg-type]
        super_admin_ids="1352529899,6586600123",  # type: ignore[arg-type]
        _env_file=None,  # type: ignore[call-arg]
    )


@pytest.fixture(scope="session")
def secret_box() -> SecretBox:
    return SecretBox(FERNET_KEY)


@pytest.fixture(scope="session")
async def db_engine() -> AsyncIterator[AsyncEngine]:
    url = _database_url()
    if not url:
        pytest.skip("no database configured for integration tests")
    schema = f"test_{secrets.token_hex(4)}"
    admin_engine = create_async_engine(url)
    async with admin_engine.begin() as conn:
        await conn.execute(text(f'CREATE SCHEMA "{schema}"'))

    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    cfg.attributes["url"] = url
    cfg.attributes["schema"] = schema
    import asyncio

    await asyncio.to_thread(command.upgrade, cfg, "head")

    engine = create_async_engine(
        url, connect_args={"server_settings": {"search_path": schema}}, pool_size=5
    )
    try:
        yield engine
    finally:
        await engine.dispose()
        async with admin_engine.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        await admin_engine.dispose()


@pytest.fixture(scope="session")
def session_factory(db_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(db_engine, expire_on_commit=False, autoflush=False)


@pytest.fixture(scope="session")
def uow_factory(session_factory: async_sessionmaker[AsyncSession]) -> UowFactory:
    return make_uow_factory(session_factory)


_TABLES = (
    "humo_transactions, humo_accounts, price_changes, exchange_rates, bitrefill_purchases, receipts, payment_cards, audit_log, emoji_registry, required_channels, settings, broadcasts, ticket_messages, "
    "support_tickets, referral_events, contests, reviews, subscriptions, payments, "
    "promo_redemptions, promo_code_products, stock_items, orders, promo_codes, banners, "
    "products, categories, admins, users"
)


@pytest.fixture
async def clean_db(db_engine: AsyncEngine) -> None:
    async with db_engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {_TABLES} RESTART IDENTITY CASCADE"))
