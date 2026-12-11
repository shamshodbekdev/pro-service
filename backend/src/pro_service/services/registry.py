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
from pro_service.humo.accounts import AccountStore
from pro_service.humo.health import HealthBoard
from pro_service.humo.login import ClientFactory, LoginWizard, telethon_client
from pro_service.services.accounts import AccountService
from pro_service.services.admin import AdminService
from pro_service.services.bitrefill import BitrefillService
from pro_service.services.cards import CardService
from pro_service.services.catalog import CatalogService
from pro_service.services.channels import ChannelGate
from pro_service.services.checkout import CheckoutService
from pro_service.services.emoji import EmojiService
from pro_service.services.fulfillment import FulfillmentService
from pro_service.services.humo import HumoPayments
from pro_service.services.pricing import PricingService
from pro_service.services.profile import ProfileService
from pro_service.services.provider_sync import ProviderSync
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
    pricing: PricingService
    provider_sync: ProviderSync
    humo_board: HealthBoard
    humo_accounts: AccountStore
    humo: HumoPayments
    humo_login: LoginWizard

    @classmethod
    def build(
        cls,
        c: Container,
        *,
        keys: BitrefillKeys | None = None,
        telegram_factory: ClientFactory = telethon_client,
    ) -> Services:
        keys = keys or BitrefillKeys(c.uow, c.secret_box, c.settings)
        stock = StockDeliveryProvider(c.secret_box)
        bitrefill = BitrefillDeliveryProvider(c.uow, keys, c.secret_box, runtime=c.runtime)
        providers: dict[DeliveryType, DeliveryProvider] = {
            DeliveryType.STOCK: stock,
            DeliveryType.BITREFILL: bitrefill,
            DeliveryType.MANUAL: ManualDeliveryProvider(),
        }
        board = HealthBoard(c.redis)
        checkout = CheckoutService(
            uow=c.uow,
            runtime=c.runtime,
            providers=providers,
            box=c.secret_box,
            listener_up=board.listener_up,
        )
        bitrefill_service = BitrefillService(keys, c.redis, c.runtime)
        pricing = PricingService(c.uow, c.runtime)

        async def account_currency() -> str | None:
            balance = await bitrefill_service.balance()
            return balance.currency.upper() if balance and balance.currency else None

        async def bot_username() -> str:
            return (await c.runtime.get()).humo_bot_username

        humo_accounts = AccountStore(c.uow, c.secret_box, board)
        fulfillment = FulfillmentService(
            uow=c.uow, checkout=checkout, bitrefill=bitrefill, stock=stock
        )
        checkout.post_payment_hooks.append(fulfillment.on_paid)
        return cls(
            container=c,
            accounts=AccountService(c.uow, c.runtime, c.settings.super_admin_ids),
            catalog=CatalogService(c.uow, c.runtime),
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
            cards=CardService(c.uow, on_change=board.bump_config),
            fulfillment=fulfillment,
            bitrefill=bitrefill_service,
            receipts=ReceiptStore(c.settings.receipt_dir, max_bytes=c.settings.receipt_max_bytes),
            pricing=pricing,
            provider_sync=ProviderSync(
                c.uow, keys, pricing, c.runtime, c.redis, account_currency=account_currency
            ),
            humo_board=board,
            humo_accounts=humo_accounts,
            humo=HumoPayments(c.uow, checkout, c.runtime, c.secret_box, board),
            humo_login=LoginWizard(
                c.redis,
                c.secret_box,
                humo_accounts,
                bot_username=bot_username,
                client_factory=telegram_factory,
            ),
        )
