"""All application services wired together (shared by bot, API and worker)."""

from __future__ import annotations

from dataclasses import dataclass

from pro_service.bitrefill.keys import BitrefillKeys
from pro_service.core.container import Container
from pro_service.delivery.base import DeliveryProvider
from pro_service.delivery.bitrefill.provider import BitrefillDeliveryProvider
from pro_service.delivery.manual.provider import ManualDeliveryProvider
from pro_service.delivery.stock.provider import StockDeliveryProvider
from pro_service.domain.enums import DeliveryType
from pro_service.services.accounts import AccountService
from pro_service.services.admin import AdminService
from pro_service.services.bitrefill import BitrefillService
from pro_service.services.cards import CardService
from pro_service.services.catalog import CatalogService
from pro_service.services.channels import ChannelGate
from pro_service.services.checkout import CheckoutService
from pro_service.services.emoji import EmojiService
from pro_service.services.fulfillment import FulfillmentService
from pro_service.services.profile import ProfileService
from pro_service.services.receipt_files import ReceiptStore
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
    admin: AdminService
    cards: CardService
    fulfillment: FulfillmentService
    bitrefill: BitrefillService
    receipts: ReceiptStore

    @classmethod
    def build(cls, c: Container, *, keys: BitrefillKeys | None = None) -> Services:
        keys = keys or BitrefillKeys(c.uow, c.secret_box, c.settings)
        stock = StockDeliveryProvider(c.secret_box)
        bitrefill = BitrefillDeliveryProvider(c.uow, keys, c.secret_box)
        providers: dict[DeliveryType, DeliveryProvider] = {
            DeliveryType.STOCK: stock,
            DeliveryType.BITREFILL: bitrefill,
            DeliveryType.MANUAL: ManualDeliveryProvider(),
        }
        checkout = CheckoutService(
            uow=c.uow, runtime=c.runtime, providers=providers, box=c.secret_box
        )
        fulfillment = FulfillmentService(
            uow=c.uow, checkout=checkout, bitrefill=bitrefill, stock=stock
        )
        checkout.post_payment_hooks.append(fulfillment.on_paid)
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
            admin=AdminService(
                uow=c.uow,
                checkout=checkout,
                box=c.secret_box,
                super_admin_ids=frozenset(c.settings.super_admin_ids),
            ),
            cards=CardService(c.uow),
            fulfillment=fulfillment,
            bitrefill=BitrefillService(keys, c.redis, c.runtime),
            receipts=ReceiptStore(c.settings.receipt_dir, max_bytes=c.settings.receipt_max_bytes),
        )
