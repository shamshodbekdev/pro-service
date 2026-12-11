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
from pro_service.db.repositories.channels import BannerRepository, ChannelRepository
from pro_service.db.repositories.misc import (
    AdminRepository,
    AuditRepository,
    EmojiRepository,
    SettingsRepository,
)
from pro_service.db.repositories.orders import (
    CardRepository,
    OrderRepository,
    PaymentRepository,
    PurchaseRepository,
    ReceiptRepository,
)
from pro_service.db.repositories.pricing import (
    HumoAccountRepository,
    HumoTxRepository,
    PriceChangeRepository,
    RateRepository,
)
from pro_service.db.repositories.promo import PromoRepository
from pro_service.db.repositories.referral import ReferralRepository
from pro_service.db.repositories.reviews import ReviewRepository
from pro_service.db.repositories.stock import StockRepository
from pro_service.db.repositories.subscriptions import SubscriptionRepository
from pro_service.db.repositories.support import SupportRepository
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
        self.stock = StockRepository(s)
        self.orders = OrderRepository(s)
        self.payments = PaymentRepository(s)
        self.cards = CardRepository(s)
        self.receipts = ReceiptRepository(s)
        self.purchases = PurchaseRepository(s)
        self.subscriptions = SubscriptionRepository(s)
        self.promo = PromoRepository(s)
        self.reviews = ReviewRepository(s)
        self.referral = ReferralRepository(s)
        self.support = SupportRepository(s)
        self.channels = ChannelRepository(s)
        self.banners = BannerRepository(s)
        self.rates = RateRepository(s)
        self.price_changes = PriceChangeRepository(s)
        self.humo_accounts = HumoAccountRepository(s)
        self.humo_tx = HumoTxRepository(s)
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        assert self._session is not None
        try:
            if exc_type is not None:
                await self._session.rollback()
            # Otherwise close() discards anything not committed without expiring the
            # loaded objects, so results stay usable after the block.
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
