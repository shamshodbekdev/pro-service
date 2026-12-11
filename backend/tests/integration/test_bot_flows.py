"""End-to-end bot flows through the real dispatcher with a recording Bot API session.

Every outgoing request is checked for valid Telegram HTML, non-empty button labels and
callback data within 64 bytes, in all three languages.
"""

from __future__ import annotations

import itertools
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import fakeredis.aioredis
import pytest
from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.methods import (
    EditMessageCaption,
    EditMessageReplyMarkup,
    EditMessageText,
    SendMessage,
    SendPhoto,
)
from aiogram.types import (
    CallbackQuery,
    Chat,
    Contact,
    InlineKeyboardMarkup,
    Message,
    PhotoSize,
    ReplyKeyboardMarkup,
    Update,
    User,
)
from sqlalchemy import select

from pro_service.bot.app import build_dispatcher
from pro_service.bot.callbacks import Buy, Cat, Lang, Menu, Ord, Prod, Rcp, Rev, Ticket
from pro_service.bot.middlewares.callback_answer import install_answer_tracker
from pro_service.bot.notifier import Notifier
from pro_service.core.config import Settings
from pro_service.core.container import Container
from pro_service.core.i18n import get_translator
from pro_service.core.security import SecretBox
from pro_service.db.models import PaymentCard, PromoCode, Receipt, RequiredChannel, Review
from pro_service.db.uow import UowFactory
from pro_service.domain.enums import CardType, OrderStatus, PromoKind
from pro_service.seed.seeder import seed
from pro_service.services.registry import Services
from pro_service.services.settings import SettingsService

from .support import ADMIN_ID, RecordingSession

pytestmark = pytest.mark.integration


class Harness:
    def __init__(self, services: Services, session: RecordingSession) -> None:
        self.services = services
        self.session = session
        self.bot = Bot(
            "42:TEST", session=session, default=DefaultBotProperties(parse_mode=ParseMode.HTML)
        )
        install_answer_tracker(self.bot)
        self.clicked: list[str] = []
        self.clicked_data: dict[str, str] = {}
        self.notifier = Notifier(self.bot, services)
        services.checkout.post_payment_hooks.insert(0, self.notifier.on_payment)
        services.fulfillment.listeners.append(self.notifier)
        self.dp = build_dispatcher(services, self.notifier, throttle_limit=10_000)
        self.update_ids = itertools.count(1)
        self.msg_ids = itertools.count(1)

    def tg_user(self, uid: int, lang: str = "uz") -> User:
        return User(
            id=uid, is_bot=False, first_name=f"Name{uid}", username=f"u{uid}", language_code=lang
        )

    async def message(
        self, uid: int, text: str | None = None, *, contact: Contact | None = None, lang: str = "uz"
    ) -> None:
        msg = Message(
            message_id=next(self.msg_ids),
            date=datetime.now(UTC),
            chat=Chat(id=uid, type="private"),
            from_user=self.tg_user(uid, lang),
            text=text,
            contact=contact,
        )
        await self.dp.feed_update(self.bot, Update(update_id=next(self.update_ids), message=msg))

    async def click(self, uid: int, data: str, *, lang: str = "uz") -> None:
        msg = Message(
            message_id=999, date=datetime.now(UTC), chat=Chat(id=uid, type="private"), text="screen"
        )
        query_id = str(next(self.update_ids))
        self.clicked.append(query_id)
        self.clicked_data[query_id] = data
        query = CallbackQuery(
            id=query_id,
            from_user=self.tg_user(uid, lang),
            chat_instance="ci",
            data=data,
            message=msg,
        )
        await self.dp.feed_update(
            self.bot, Update(update_id=next(self.update_ids), callback_query=query)
        )

    async def photo(self, uid: int, file_id: str = "AgAC-receipt", *, lang: str = "uz") -> None:
        msg = Message(
            message_id=next(self.msg_ids),
            date=datetime.now(UTC),
            chat=Chat(id=uid, type="private"),
            from_user=self.tg_user(uid, lang),
            photo=[PhotoSize(file_id=file_id, file_unique_id="u1", width=800, height=600)],
        )
        await self.dp.feed_update(self.bot, Update(update_id=next(self.update_ids), message=msg))

    async def register(self, uid: int, lang: str, *, payload: str | None = None) -> None:
        await self.message(uid, "/start" + (f" {payload}" if payload else ""), lang=lang)
        await self.click(uid, Lang(code=lang).pack(), lang=lang)
        await self.message(uid, "Ali Valiyev", lang=lang)
        await self.message(
            uid,
            contact=Contact(phone_number="998901234567", first_name="Ali", user_id=uid),
            lang=lang,
        )


_HARNESS: Harness | None = None


@pytest.fixture
async def harness(
    clean_db: None,
    db_engine: Any,
    session_factory: Any,
    uow_factory: UowFactory,
    settings: Settings,
    secret_box: SecretBox,
) -> AsyncIterator[Harness]:
    """One dispatcher per process (aiogram routers are module singletons), fresh data per test."""
    global _HARNESS
    if _HARNESS is None:
        container = Container(
            settings=settings,
            engine=db_engine,
            session_factory=session_factory,
            uow=uow_factory,
            redis=fakeredis.aioredis.FakeRedis(decode_responses=True),
            translator=get_translator(),
            secret_box=secret_box,
            runtime=SettingsService(uow_factory, ttl=0),
        )
        _HARNESS = Harness(Services.build(container), RecordingSession())
    h = _HARNESS
    await h.services.container.redis.flushall()
    h.services.emoji.invalidate()
    h.session.reset()
    h.clicked.clear()
    h.session.member_status = "member"
    async with uow_factory() as uow:
        await seed(uow, secret_box)
        uow.cards.add(
            PaymentCard(
                number="8600123412345678",
                holder_name="ALI VALIYEV",
                card_type=CardType.UZCARD,
                bank="Bank",
                is_primary=True,
                is_active=True,
            )
        )
        await uow.commit()
    yield h
    # Behaves like an ordinary bot: nothing is ever deleted, no button keeps spinning.
    assert h.session.deleted == []
    missing = set(h.clicked) - h.session.answered_ids
    assert not missing, f"unanswered callback queries: {sorted(h.clicked_data[i] for i in missing)}"


def t(key: str, lang: str, **kw: Any) -> str:
    return get_translator().t(key, lang, **kw)


@pytest.mark.parametrize("lang", ["uz", "ru", "en"])
async def test_full_customer_journey(harness: Harness, lang: str) -> None:
    h, uid = harness, 5000 + ["uz", "ru", "en"].index(lang)
    await h.register(uid, lang)
    user = await h.services.accounts.get(uid)
    assert user is not None and user.is_registered and user.phone == "+998901234567"
    assert user.language == lang
    assert any(t("reg.done", lang) in x for x in h.session.texts())

    # Every main-menu entry renders exactly its own screen.
    for key, marker in [
        ("subscriptions", "catalog.all"),
        ("history", "history.empty"),
        ("profile", "profile.title"),
        ("expiry", "subs.empty"),
        ("reviews", "reviews.choose_service"),
        ("contest", "contest.rules"),
        ("rating", "rating.title"),
    ]:
        h.session.requests.clear()
        await h.message(uid, t(f"menu.{key}", lang), lang=lang)
        sent = h.session.texts()[-1]
        expected = t(marker, lang, reg=1, buy=100).split("{")[0][:20]
        if key == "subscriptions":
            labels = [b.text for row in h.session.last_markup().inline_keyboard for b in row]
            assert any(t("catalog.all", lang) in label for label in labels)
        else:
            assert expected.replace("<b>", "")[:12] in sent.replace("<b>", "")

    # Browse → buy → card transfer → receipt → admin approval → delivery.
    await h.message(ADMIN_ID, "/start", lang="ru")  # the admin has a chat with the bot
    cats = await h.services.catalog.categories()
    ai = next(c for c in cats if c.category.slug == "ai")
    await h.click(uid, Cat(id=ai.category.id).pack(), lang=lang)
    labels = [b.text for row in h.session.last_markup().inline_keyboard for b in row]
    assert any("220" in label for label in labels)  # prices stay visible
    page = await h.services.catalog.products(category_id=ai.category.id)
    product = page.items[0].product
    await h.click(uid, Prod(id=product.id, cat=ai.category.id).pack(), lang=lang)
    h.session.requests.clear()
    await h.click(uid, Buy(id=product.id).pack(), lang=lang)
    async with h.services.container.uow() as uow:
        order_page, _ = await uow.orders.list_for_user(uid)
    order = order_page[0]
    assert order.status is OrderStatus.AWAITING_PAYMENT
    # The order is a new message with the card (one-tap copy) and the receipt button.
    screen = next(r for r in h.session.requests if isinstance(r, SendMessage))
    assert "<code>8600 1234 1234 5678</code>" in screen.text
    assert "ALI VALIYEV" in screen.text and f"BOT-{order.id}" in screen.text
    assert "TEST" not in screen.text.upper() and "ТЕСТ" not in screen.text.upper()
    assert isinstance(screen.reply_markup, InlineKeyboardMarkup)
    buttons = {b.text: b for row in screen.reply_markup.inline_keyboard for b in row}
    assert buttons[t("pay.send_receipt_btn", lang)].style == "success"
    assert any(b.style == "danger" for b in buttons.values())  # cancel

    await h.click(uid, Ord(id=order.id, a="rc").pack(), lang=lang)
    await h.message(uid, "just text", lang=lang)
    assert t("pay.receipt_expected", lang) in h.session.texts()[-1]
    h.session.requests.clear()
    await h.photo(uid, lang=lang)
    assert any(f"BOT-{order.id}" in x for x in h.session.texts())
    receipt_note = t("pay.receipt_received", lang, icon="", order_id="").split("<b>")[1][:12]
    assert any(receipt_note in x for x in h.session.texts())
    # Every admin got the receipt with Approve / Reject.
    to_admin = [r for r in h.session.sent_to(ADMIN_ID) if isinstance(r, SendPhoto)]
    assert to_admin and to_admin[0].photo == "AgAC-receipt"
    assert isinstance(to_admin[0].reply_markup, InlineKeyboardMarkup)
    styles = [b.style for row in to_admin[0].reply_markup.inline_keyboard for b in row]
    assert styles[:2] == ["success", "danger"]
    async with h.services.container.uow() as uow:
        receipt = (await uow.session.execute(select(Receipt))).scalar_one()
    assert receipt.file_path and receipt.mime_type == "image/jpeg"

    h.session.requests.clear()
    await h.click(ADMIN_ID, Rcp(id=order.id, a="ok").pack(), lang="ru")
    delivery = [
        r for r in h.session.sent_to(uid) if isinstance(r, SendMessage) and r.protect_content
    ]
    assert any("proservice.test" in d.text for d in delivery)
    # The admin's receipt message now says who approved it.
    assert any(isinstance(r, EditMessageCaption) for r in h.session.requests)
    # The payment result is new messages; the order message only loses its stale buttons.
    assert not any(isinstance(r, EditMessageText) for r in h.session.requests)
    assert any(isinstance(r, EditMessageReplyMarkup) for r in h.session.requests)
    # A second click (another admin, or a double tap) changes nothing.
    h.session.requests.clear()
    await h.click(ADMIN_ID, Rcp(id=order.id, a="ok").pack(), lang="ru")
    assert not [r for r in h.session.sent_to(uid) if isinstance(r, SendMessage)]

    # History, find by id (valid + invalid), credentials again.
    await h.click(uid, Menu(to="find").pack(), lang=lang)
    await h.message(uid, "BOT-abc", lang=lang)
    assert t("errors.order_id_invalid", lang) in h.session.texts()[-1]
    await h.message(uid, f"bot{order.id}", lang=lang)
    assert f"BOT-{order.id}" in h.session.texts()[-1]
    await h.click(uid, Ord(id=order.id, a="cr").pack(), lang=lang)
    assert "proservice.test" in h.session.texts()[-1]

    # Subscriptions now show the product with days left.
    await h.message(uid, t("menu.expiry", lang), lang=lang)
    assert t("subs.title", lang).split("<")[0] in h.session.texts()[-1]

    # Review: rate → text → admins notified.
    await h.click(uid, Rev(a="o", order=order.id).pack(), lang=lang)
    await h.click(uid, Rev(a="st", order=order.id, stars=5).pack(), lang=lang)
    await h.message(uid, "Zo'r <servis> & tez!", lang=lang)
    assert any(t("reviews.thanks", lang) in x for x in h.session.texts()[-3:])
    async with h.services.container.uow() as uow:
        review = (await uow.session.execute(select(Review))).scalar_one()
    assert review.rating == 5 and review.text == "Zo'r <servis> & tez!"

    # Support round trip with an admin.
    await h.message(uid, t("menu.support", lang), lang=lang)
    await h.message(uid, "Salom, yordam kerak", lang=lang)
    assert any("#" in x for x in h.session.texts()[-3:])
    h.session.requests.clear()
    async with h.services.container.uow() as uow:
        ticket = await uow.support.open_for_user(uid)
    assert ticket is not None
    await h.click(ADMIN_ID, Ticket(id=ticket.id, a="r").pack(), lang="ru")
    await h.message(ADMIN_ID, "Javob: hammasi joyida", lang="ru")
    assert any(
        "hammasi joyida" in r.text for r in h.session.sent_to(uid) if isinstance(r, SendMessage)
    )


async def test_referral_and_promo_and_language_switch(harness: Harness) -> None:
    h = harness
    await h.register(7001, "uz")
    await h.register(7002, "ru", payload="ref_7001")
    referee = await h.services.accounts.get(7002)
    assert referee is not None and referee.referrer_id == 7001
    assert any("+1" in r.text for r in h.session.sent_to(7001) if isinstance(r, SendMessage))

    # Self-referral is ignored.
    await h.register(7003, "en", payload="ref_7003")
    me = await h.services.accounts.get(7003)
    assert me is not None and me.referrer_id is None

    # Promo code on the order screen.
    async with h.services.container.uow() as uow:
        uow.session.add(PromoCode(code="SALE5", kind=PromoKind.PERCENT, value=5))
        await uow.commit()
    page = await h.services.catalog.products()
    product = page.items[0].product
    await h.click(7002, Buy(id=product.id).pack(), lang="ru")
    async with h.services.container.uow() as uow:
        orders, _ = await uow.orders.list_for_user(7002)
    await h.click(7002, Ord(id=orders[0].id, a="pr").pack(), lang="ru")
    await h.message(7002, "NOPE", lang="ru")
    assert t("errors.promo_invalid", "ru") in h.session.texts()[-1]
    await h.message(7002, "sale5", lang="ru")
    assert any("SALE5" in x for x in h.session.texts()[-2:])

    # Language switch re-sends the main keyboard in the new language.
    await h.click(7002, Lang(code="en").pack(), lang="ru")
    assert any(t("lang.changed", "en") in x for x in h.session.texts()[-2:])
    user = await h.services.accounts.get(7002)
    assert user is not None and user.language == "en"


async def test_channel_gate_blocks_until_joined(harness: Harness) -> None:
    h = harness
    await h.register(8001, "uz")
    await h.services.container.runtime.update({"channel_check_enabled": True}, admin_id=0)
    async with h.services.container.uow() as uow:
        uow.session.add(
            RequiredChannel(chat_id=-100123, title="Pro News", invite_url="https://t.me/pro")
        )
        await uow.commit()
    h.session.member_status = "left"
    await h.services.container.redis.flushall()
    await h.message(8001, t("menu.profile", "uz"))
    assert t("channels.text", "uz", icon="📢")[:30] in h.session.texts()[-1]
    await h.click(8001, Menu(to="chk").pack())
    assert not any(t("profile.title", "uz") in x for x in h.session.texts()[-1:])
    h.session.member_status = "member"
    await h.click(8001, Menu(to="chk").pack())
    await h.message(8001, t("menu.profile", "uz"))
    assert t("profile.title", "uz") in h.session.texts()[-1]


async def test_unregistered_user_is_sent_to_onboarding(harness: Harness) -> None:
    h = harness
    await h.message(9001, "/start")
    await h.click(9001, Lang(code="uz").pack())
    await h.message(9001, "1")  # digits are not a name
    assert t("reg.name_invalid", "uz") in h.session.texts()[-1]
    await h.message(9001, "Vali")
    # A foreign contact is refused.
    await h.message(9001, contact=Contact(phone_number="+99890", first_name="x", user_id=1))
    assert t("reg.phone_foreign", "uz") in h.session.texts()[-1]
    user = await h.services.accounts.get(9001)
    assert user is not None and not user.is_registered


async def test_start_sends_one_welcome_with_keyboard(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    h = harness
    container = h.services.container
    monkeypatch.setattr(
        container,
        "settings",
        container.settings.model_copy(
            update={"miniapp_enabled": True, "public_base_url": "https://shop.example"}
        ),
    )
    await h.register(7100, "uz")
    start = len(h.session.requests)
    await h.message(7100, "/start")
    sent = [r for r in h.session.requests[start:] if isinstance(r, SendMessage)]
    keyboards = [r.reply_markup for r in sent if isinstance(r.reply_markup, ReplyKeyboardMarkup)]
    assert keyboards, "main keyboard was not sent"
    layout = [[b.text for b in row] for row in keyboards[-1].keyboard]
    assert layout == [
        ["🛍 Obunalar"],
        ["🧾 Xaridlar tarixi", "👤 Profil"],
        ["⏳ Obunam qachon tugaydi?"],
        ["⭐️ Sharhlar", "🏆 Konkurs"],
        ["📊 Reyting", "🌐 Til"],
        ["💬 Admin bilan aloqa"],
    ]
    assert keyboards[-1].resize_keyboard and keyboards[-1].is_persistent
    # Exactly one message: the greeting carries the reply keyboard and points to the
    # menu button that opens the shop.
    assert len(sent) == 1
    welcome = sent[0]
    assert '<tg-emoji emoji-id="' in welcome.text  # premium emoji in the greeting
    assert "Pro Service" in welcome.text and "Do'konni ochish" in welcome.text

    # Every label of every language opens its screen (keyboard taps send a new message).
    for row in layout:
        for label in row:
            before = len(h.session.requests)
            await h.message(7100, label)
            new = h.session.requests[before:]
            assert any(isinstance(r, SendMessage) for r in new), label
            assert not any(isinstance(r, EditMessageText) for r in new), label


async def test_admin_command_shows_stats_only_to_admins(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    h = harness
    container = h.services.container
    monkeypatch.setattr(
        container,
        "settings",
        container.settings.model_copy(
            update={"miniapp_enabled": True, "public_base_url": "https://shop.example"}
        ),
    )
    admin_id = 1352529899
    await h.register(admin_id, "uz")
    await h.register(7200, "uz")
    before = len(h.session.requests)
    await h.message(admin_id, "/admin")
    sent = [r for r in h.session.requests[before:] if isinstance(r, SendMessage)]
    panel = sent[-1]
    assert "Admin panel" in panel.text and "Foydalanuvchilar: 2" in panel.text
    assert isinstance(panel.reply_markup, InlineKeyboardMarkup)
    button = panel.reply_markup.inline_keyboard[0][0]
    assert button.web_app is not None and button.web_app.url == "https://shop.example/admin"

    before = len(h.session.requests)
    await h.message(7200, "/admin")
    texts = [r.text for r in h.session.requests[before:] if isinstance(r, SendMessage)]
    assert all("Admin panel" not in t for t in texts)


async def test_admin_rejects_receipt_with_reason_and_user_resends(harness: Harness) -> None:
    h = harness
    await h.message(ADMIN_ID, "/start", lang="uz")
    await h.register(7300, "ru")
    page = await h.services.catalog.products()
    product = page.items[0].product
    await h.click(7300, Buy(id=product.id).pack(), lang="ru")
    async with h.services.container.uow() as uow:
        orders, _ = await uow.orders.list_for_user(7300)
    order = orders[0]
    await h.click(7300, Ord(id=order.id, a="rc").pack(), lang="ru")
    await h.photo(7300, "AgAC-first", lang="ru")

    await h.click(ADMIN_ID, Rcp(id=order.id, a="no").pack())
    labels = [b.text for row in h.session.last_markup().inline_keyboard for b in row]
    assert t("admin.reject_reason.amount", "uz") in labels
    h.session.requests.clear()
    await h.click(ADMIN_ID, Rcp(id=order.id, a="r", n=0).pack())
    notice = [r for r in h.session.sent_to(7300) if isinstance(r, SendMessage)]
    # The customer reads the reason in their own language and can send a new receipt.
    assert notice and t("admin.reject_reason.amount", "ru") in notice[-1].text
    assert isinstance(notice[-1].reply_markup, InlineKeyboardMarkup)
    labels = [b.text for row in notice[-1].reply_markup.inline_keyboard for b in row]
    assert t("pay.send_new_receipt_btn", "ru") in labels
    assert (await h.services.checkout.get_order(order.id, 7300)).status is OrderStatus.REJECTED

    # A custom reason is typed by the admin; the second receipt is rejected with it.
    await h.click(7300, Ord(id=order.id, a="rc").pack(), lang="ru")
    await h.photo(7300, "AgAC-second", lang="ru")
    await h.click(ADMIN_ID, Rcp(id=order.id, a="c").pack())
    h.session.requests.clear()
    await h.message(ADMIN_ID, "Chekda <sana> yo'q")
    notice = [r for r in h.session.sent_to(7300) if isinstance(r, SendMessage)]
    assert notice and "Chekda &lt;sana&gt;" in notice[-1].text
    order_now = await h.services.checkout.get_order(order.id, 7300)
    assert (
        order_now.status is OrderStatus.REJECTED and order_now.reject_reason == "Chekda <sana> yo'q"
    )


async def test_stuck_delivery_alerts_admins_who_deliver_by_hand(harness: Harness) -> None:
    from pro_service.bot.callbacks import Ful
    from pro_service.db.models import Product
    from pro_service.domain.enums import DeliveryType

    h = harness
    await h.message(ADMIN_ID, "/start", lang="uz")
    await h.register(7400, "en")
    page = await h.services.catalog.products()
    product = page.items[0].product
    async with h.services.container.uow() as uow:
        row = await uow.session.get(Product, product.id)
        assert row is not None
        row.delivery_type = DeliveryType.BITREFILL  # linked to nothing and no key: must stop
        await uow.commit()
    order = await h.services.checkout.create_order(7400, product.id)
    await h.click(7400, Ord(id=order.id, a="rc").pack(), lang="en")
    await h.photo(7400, lang="en")
    h.session.requests.clear()
    await h.click(ADMIN_ID, Rcp(id=order.id, a="ok").pack())
    await h.services.fulfillment.wait_idle()

    # The customer hears a calm word, never the technical reason.
    to_user = [r.text for r in h.session.sent_to(7400) if isinstance(r, SendMessage)]
    assert any("being prepared" in x for x in to_user)
    assert not any("Bitrefill" in x for x in to_user)
    alert = [
        r
        for r in h.session.sent_to(ADMIN_ID)
        if isinstance(r, SendMessage) and t("admin.attention_reason.not_linked", "uz") in r.text
    ]
    assert alert and isinstance(alert[0].reply_markup, InlineKeyboardMarkup)
    data = [b.callback_data for row in alert[0].reply_markup.inline_keyboard for b in row]
    assert Ful(id=order.id, a="rt").pack() in data and Ful(id=order.id, a="dm").pack() in data

    await h.click(ADMIN_ID, Ful(id=order.id, a="dm").pack())
    h.session.requests.clear()
    await h.message(ADMIN_ID, "CODE-1234 <b>")
    delivered = [
        r for r in h.session.sent_to(7400) if isinstance(r, SendMessage) and r.protect_content
    ]
    assert delivered and "CODE-1234 &lt;b&gt;" in delivered[0].text
    final = await h.services.checkout.get_order(order.id, 7400)
    assert final.status is OrderStatus.DELIVERED
