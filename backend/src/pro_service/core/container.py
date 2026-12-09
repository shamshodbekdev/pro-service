"""Composition root shared by the bot, the API, the worker and the CLI."""

from __future__ import annotations

from dataclasses import dataclass

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from pro_service.core.config import Settings
from pro_service.core.i18n import Translator, get_translator
from pro_service.core.security import SecretBox
from pro_service.db.session import create_engine, create_session_factory
from pro_service.db.uow import UowFactory, make_uow_factory
from pro_service.services.settings import SettingsService


@dataclass
class Container:
    settings: Settings
    engine: AsyncEngine
    session_factory: async_sessionmaker[AsyncSession]
    uow: UowFactory
    redis: Redis
    translator: Translator
    secret_box: SecretBox
    runtime: SettingsService

    @classmethod
    def build(cls, settings: Settings, *, app_name: str) -> Container:
        engine = create_engine(settings, application_name=f"pro-service-{app_name}")
        session_factory = create_session_factory(engine)
        uow = make_uow_factory(session_factory)
        return cls(
            settings=settings,
            engine=engine,
            session_factory=session_factory,
            uow=uow,
            redis=Redis.from_url(settings.redis_url.get_secret_value(), decode_responses=True),
            translator=get_translator(),
            secret_box=SecretBox(settings.stock_encryption_key.get_secret_value()),
            runtime=SettingsService(uow),
        )

    async def close(self) -> None:
        await self.redis.aclose()
        await self.engine.dispose()
