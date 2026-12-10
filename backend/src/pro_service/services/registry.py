"""All application services wired together (shared by bot, API and worker)."""

from __future__ import annotations

from dataclasses import dataclass

from pro_service.core.config import PaymentMode
from pro_service.core.container import Container
from pro_service.delivery.base import DeliveryProvider
from pro_service.delivery.demo.provider import DemoDeliveryProvider
from pro_service.delivery.stock.provider import StockDeliveryProvider
from pro_service.payments.registry import PaymentRegistry
from pro_service.services.accounts import AccountService
from pro_service.services.admin import AdminService
from pro_service.services.catalog import CatalogService
from pro_service.services.channels import ChannelGate
from pro_service.services.checkout import CheckoutService
from pro_service.services.emoji import EmojiService
from pro_service.services.profile import ProfileService
from pro_service.services.referral import ReferralService
from pro_service.services.reviews import ReviewService
from pro_service.services.subscriptions import SubscriptionService
from pro_service.services.support import SupportService


@dataclass
class Services:
    container: Container
    accounts: AccountService
    catalog: CatalogService
    checkout: CheckoutService
    subscriptions: SubscriptionService
    reviews: ReviewService
    referral: ReferralService
    support: SupportService
    profile: ProfileService
    emoji: EmojiService
    channels: ChannelGate
    payments: PaymentRegistry
    admin: AdminService

    @classmethod
    def build(cls, c: Container) -> Services:
        payments = PaymentRegistry(c.settings)
        delivery: DeliveryProvider = (
            DemoDeliveryProvider(c.secret_box)
            if c.settings.payment_mode is PaymentMode.DEMO
            else StockDeliveryProvider(c.secret_box)
        )
        checkout = CheckoutService(
            uow=c.uow, runtime=c.runtime, payments=payments, delivery=delivery, box=c.secret_box
        )
        return cls(
            container=c,
            accounts=AccountService(c.uow, c.runtime, c.settings.super_admin_ids),
            catalog=CatalogService(c.uow),
            checkout=checkout,
            subscriptions=SubscriptionService(c.uow, checkout),
            reviews=ReviewService(c.uow),
            referral=ReferralService(c.uow, c.runtime),
            support=SupportService(c.uow),
            profile=ProfileService(c.uow),
            emoji=EmojiService(c.uow, c.runtime),
            channels=ChannelGate(c.uow, c.runtime, c.redis),
            payments=payments,
            admin=AdminService(
                uow=c.uow,
                checkout=checkout,
                box=c.secret_box,
                super_admin_ids=frozenset(c.settings.super_admin_ids),
            ),
        )
