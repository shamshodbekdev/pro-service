from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import timedelta

import pytest

from pro_service.core.config import Settings
from pro_service.core.security import SecretBox
from pro_service.db.base import utcnow
from pro_service.db.models import Category, Product, StockItem, User
from pro_service.db.uow import UowFactory
from pro_service.delivery.demo.provider import DemoDeliveryProvider
from pro_service.domain.enums import StockStatus
from pro_service.payments.registry import PaymentRegistry
from pro_service.services.accounts import AccountService
from pro_service.services.checkout import CheckoutService
from pro_service.services.referral import ReferralService
from pro_service.services.reviews import ReviewService
from pro_service.services.settings import SettingsService
from pro_service.services.subscriptions import SubscriptionService
from pro_service.services.support import SupportService


@dataclass
class Clock:
    now: object = None

    def __post_init__(self) -> None:
        self.now = utcnow()

    def __call__(self):  # type: ignore[no-untyped-def]
        return self.now

    def advance(self, **kw: float) -> None:
        self.now = self.now + timedelta(**kw)  # type: ignore[operator]


@dataclass
class World:
    uow: UowFactory
    runtime: SettingsService
    checkout: CheckoutService
    accounts: AccountService
    subscriptions: SubscriptionService
    reviews: ReviewService
    referral: ReferralService
    support: SupportService
    box: SecretBox
    clock: Clock

    async def user(self, uid: int, *, referrer: int | None = None, registered: bool = True) -> User:
        async with self.uow() as uow:
            user = User(
                id=uid,
                first_name=f"U{uid}",
                full_name=f"User {uid}",
                language="uz",
                referrer_id=referrer,
                registered_at=utcnow() if registered else None,
            )
            uow.users.add(user)
            await uow.commit()
            return user

    async def product(self, *, price: int = 75_000, stock: int = 3, days: int = 30) -> Product:
        async with self.uow() as uow:
            cat = await uow.categories.get_by_slug("t")
            if cat is None:
                cat = Category(slug="t", name={"uz": "Test"}, position=0)
                uow.categories.add(cat)
                await uow.flush()
            n = len(await uow.products.stock_counts()) + 1
            product = Product(
                category_id=cat.id,
                slug=f"p-{n}-{price}",
                service="canva",
                name={"uz": f"Product {n}", "ru": f"Товар {n}", "en": f"Product {n}"},
                duration_days=days,
                price_tiyin=price * 100,
            )
            uow.products.add(product)
            await uow.flush()
            for i in range(stock):
                payload = f"login-{product.id}-{i}:pass"
                uow.session.add(
                    StockItem(
                        product_id=product.id,
                        payload_enc=self.box.encrypt(payload),
                        payload_hash=hashlib.sha256(payload.encode()).hexdigest(),
                        status=StockStatus.AVAILABLE,
                    )
                )
            await uow.commit()
            return product


@pytest.fixture
async def world(
    clean_db: None, uow_factory: UowFactory, settings: Settings, secret_box: SecretBox
) -> World:
    runtime = SettingsService(uow_factory, ttl=0)
    clock = Clock()
    checkout = CheckoutService(
        uow=uow_factory,
        runtime=runtime,
        payments=PaymentRegistry(settings),
        delivery=DemoDeliveryProvider(secret_box),
        box=secret_box,
        clock=clock,
    )
    return World(
        uow=uow_factory,
        runtime=runtime,
        checkout=checkout,
        accounts=AccountService(uow_factory, runtime, settings.super_admin_ids),
        subscriptions=SubscriptionService(uow_factory, checkout),
        reviews=ReviewService(uow_factory),
        referral=ReferralService(uow_factory, runtime),
        support=SupportService(uow_factory),
        box=secret_box,
        clock=clock,
    )
