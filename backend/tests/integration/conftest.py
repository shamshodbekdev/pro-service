from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import fakeredis.aioredis
import pytest
from sqlalchemy import func, select

from pro_service.bitrefill.client import BitrefillClient
from pro_service.bitrefill.keys import BitrefillKeys
from pro_service.core.config import Settings
from pro_service.core.security import SecretBox
from pro_service.db.base import utcnow
from pro_service.db.models import Category, Order, PaymentCard, Product, StockItem, User
from pro_service.db.uow import UowFactory
from pro_service.delivery.base import DeliveryProvider
from pro_service.delivery.bitrefill.provider import BitrefillDeliveryProvider
from pro_service.delivery.manual.provider import ManualDeliveryProvider
from pro_service.delivery.stock.provider import StockDeliveryProvider
from pro_service.domain.enums import CardType, DeliveryType, StockStatus
from pro_service.humo.health import HealthBoard
from pro_service.services.accounts import AccountService
from pro_service.services.cards import CardService
from pro_service.services.checkout import CheckoutService, ReceiptFile, ReviewResult
from pro_service.services.fulfillment import FulfillmentService
from pro_service.services.humo import HumoPayments
from pro_service.services.pricing import PricingService
from pro_service.services.provider_sync import ProviderSync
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


BITREFILL_URL = "https://bitrefill.test/v2"
CARD_NUMBER = "8600123412345678"
ADMIN = 1352529899


async def no_sleep(_: float) -> None:
    return None


@dataclass
class World:
    uow: UowFactory
    runtime: SettingsService
    checkout: CheckoutService
    fulfillment: FulfillmentService
    bitrefill: BitrefillDeliveryProvider
    keys: BitrefillKeys
    cards: CardService
    accounts: AccountService
    subscriptions: SubscriptionService
    reviews: ReviewService
    referral: ReferralService
    support: SupportService
    box: SecretBox
    clock: Clock
    redis: Any
    board: HealthBoard
    pricing: PricingService
    sync: ProviderSync
    humo: HumoPayments

    async def listener_up(self, up: bool = True) -> None:
        """Pretend the HUMO listener process is (or is not) connected."""
        if up:
            await self.board.write(state="connected", account="Shop (@shop)", cards=1)
        else:
            await self.redis.delete("ps:humo:health")

    async def auto_card(
        self, number: str = "9860111122224444", *, primary: bool = False
    ) -> PaymentCard:
        async with self.uow() as uow:
            card = PaymentCard(
                number=number,
                holder_name="SHOP OWNER",
                card_type=CardType.HUMO,
                bank="Test bank",
                is_primary=primary,
                is_active=True,
                auto_enabled=True,
            )
            uow.cards.add(card)
            await uow.commit()
            return card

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

    async def card(
        self, number: str = CARD_NUMBER, *, primary: bool = True, active: bool = True
    ) -> PaymentCard:
        async with self.uow() as uow:
            card = PaymentCard(
                number=number,
                holder_name="ALI VALIYEV",
                card_type=CardType.HUMO,
                bank="Test bank",
                is_primary=primary,
                is_active=active,
            )
            uow.cards.add(card)
            await uow.commit()
            return card

    async def admin_stock(self, product_id: int, payload: str) -> None:
        async with self.uow() as uow:
            uow.session.add(
                StockItem(
                    product_id=product_id,
                    payload_enc=self.box.encrypt(payload),
                    payload_hash=hashlib.sha256(payload.encode()).hexdigest(),
                    status=StockStatus.AVAILABLE,
                )
            )
            await uow.commit()

    async def receipt(self, order_id: int, user_id: int) -> None:
        await self.checkout.submit_receipt(
            order_id, user_id, ReceiptFile(kind="photo", file_id=f"file-{order_id}")
        )

    async def pay(self, order: Order, user_id: int | None = None) -> ReviewResult:
        """Receipt and approval: the order is paid through the manual flow."""
        await self.receipt(order.id, user_id or order.user_id)
        return await self.checkout.approve(order.id, admin_id=ADMIN)

    async def product(
        self,
        *,
        price: int = 75_000,
        stock: int = 3,
        days: int = 30,
        delivery: DeliveryType = DeliveryType.STOCK,
        bitrefill: str | None = None,
        package: str | None = "pkg-10",
    ) -> Product:
        async with self.uow() as uow:
            cat = await uow.categories.get_by_slug("t")
            if cat is None:
                cat = Category(slug="t", name={"uz": "Test"}, position=0)
                uow.categories.add(cat)
                await uow.flush()
            n = (
                await uow.session.execute(select(func.count()).select_from(Product))
            ).scalar_one() + 1
            product = Product(
                category_id=cat.id,
                slug=f"p-{n}-{price}",
                service="canva",
                name={"uz": f"Product {n}", "ru": f"Товар {n}", "en": f"Product {n}"},
                duration_days=days,
                price_tiyin=price * 100,
                delivery_type=delivery,
                bitrefill_product_id=bitrefill,
                bitrefill_package_id=package if bitrefill else None,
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
def telegram_factory() -> Any:
    """The Telegram client used by the HUMO login wizard; HUMO tests replace it."""
    from pro_service.humo.login import telethon_client

    return telethon_client


@pytest.fixture
async def world(
    clean_db: None, uow_factory: UowFactory, settings: Settings, secret_box: SecretBox
) -> World:
    runtime = SettingsService(uow_factory, ttl=0)
    clock = Clock()
    keys = BitrefillKeys(
        uow_factory,
        secret_box,
        settings,
        ttl=0,
        client_factory=lambda key: BitrefillClient(key, base_url=BITREFILL_URL, sleep=no_sleep),
    )
    stock = StockDeliveryProvider(secret_box)
    bitrefill = BitrefillDeliveryProvider(
        uow_factory, keys, secret_box, runtime=runtime, clock=clock
    )
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    board = HealthBoard(redis)
    providers: dict[DeliveryType, DeliveryProvider] = {
        DeliveryType.STOCK: stock,
        DeliveryType.BITREFILL: bitrefill,
        DeliveryType.MANUAL: ManualDeliveryProvider(),
    }
    checkout = CheckoutService(
        uow=uow_factory,
        runtime=runtime,
        providers=providers,
        box=secret_box,
        clock=clock,
        listener_up=board.listener_up,
        rng=random.Random(7),
    )
    pricing = PricingService(uow_factory, runtime, clock=clock)

    async def account_currency() -> str | None:
        return "USD"

    fulfillment = FulfillmentService(
        uow=uow_factory,
        checkout=checkout,
        bitrefill=bitrefill,
        stock=stock,
        clock=clock,
        sleep=no_sleep,
    )
    checkout.post_payment_hooks.append(fulfillment.on_paid)
    world = World(
        uow=uow_factory,
        runtime=runtime,
        checkout=checkout,
        fulfillment=fulfillment,
        bitrefill=bitrefill,
        keys=keys,
        cards=CardService(uow_factory, on_change=board.bump_config),
        accounts=AccountService(uow_factory, runtime, settings.super_admin_ids),
        subscriptions=SubscriptionService(uow_factory, checkout),
        reviews=ReviewService(uow_factory),
        referral=ReferralService(uow_factory, runtime),
        support=SupportService(uow_factory),
        box=secret_box,
        clock=clock,
        redis=redis,
        board=board,
        pricing=pricing,
        sync=ProviderSync(
            uow_factory,
            keys,
            pricing,
            runtime,
            redis,
            account_currency=account_currency,
            clock=clock,
            gap=0,
        ),
        humo=HumoPayments(uow_factory, checkout, runtime, secret_box, board, clock=clock),
    )
    await world.card()
    return world
