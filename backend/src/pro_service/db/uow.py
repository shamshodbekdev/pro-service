"""Unit of Work: one transaction, many repositories.

Usage::

    async with uow_factory() as uow:
        user = await uow.users.get(42)
        ...
        await uow.commit()

Leaving the block without ``commit()`` rolls the transaction back.
"""

from __future__ import annotations

from collections.abc import Callable
from types import TracebackType
from typing import Self

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from pro_service.db.repositories.catalog import CategoryRepository, ProductRepository
from pro_service.db.repositories.misc import (
    AdminRepository,
    AuditRepository,
    EmojiRepository,
    SettingsRepository,
)
from pro_service.db.repositories.users import UserRepository


class UnitOfWork:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory
        self._session: AsyncSession | None = None

    @property
    def session(self) -> AsyncSession:
        if self._session is None:
            raise RuntimeError("UnitOfWork used outside of 'async with'")
        return self._session

    async def __aenter__(self) -> Self:
        self._session = self._session_factory()
        s = self._session
        self.users = UserRepository(s)
        self.admins = AdminRepository(s)
        self.categories = CategoryRepository(s)
        self.products = ProductRepository(s)
        self.settings = SettingsRepository(s)
        self.emoji = EmojiRepository(s)
        self.audit = AuditRepository(s)
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        assert self._session is not None
        try:
            if exc_type is not None or self._session.in_transaction():
                await self._session.rollback()
        finally:
            await self._session.close()
            self._session = None

    async def commit(self) -> None:
        await self.session.commit()

    async def flush(self) -> None:
        await self.session.flush()


UowFactory = Callable[[], UnitOfWork]


def make_uow_factory(session_factory: async_sessionmaker[AsyncSession]) -> UowFactory:
    return lambda: UnitOfWork(session_factory)
