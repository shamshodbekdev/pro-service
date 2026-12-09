"""End-to-end bot flows through the real dispatcher with a recording Bot API session.

Every outgoing request is checked for valid Telegram HTML, non-empty button labels and
callback data within 64 bytes, in all three languages.
"""

from __future__ import annotations

import itertools
from datetime import UTC, datetime
from html.parser import HTMLParser
from typing import Any

import fakeredis.aioredis
import pytest
from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.base import BaseSession
from aiogram.enums import ParseMode
from aiogram.methods import (
    EditMessageText,
    GetChatMember,
    GetMe,
    SendMessage,
    SendPhoto,
    TelegramMethod,
)
from aiogram.types import (
    CallbackQuery,
    Chat,
    ChatMemberLeft,
    ChatMemberMember,
    Contact,
    InlineKeyboardMarkup,
    Message,
    Update,
    User,
)
from sqlalchemy import select

from pro_service.bot.app import build_dispatcher
from pro_service.bot.callbacks import Buy, Cat, Lang, Menu, Ord, Pay, Prod, Rev, Ticket
from pro_service.bot.notifier import Notifier
from pro_service.core.config import Settings
from pro_service.core.container import Container
from pro_service.core.i18n import get_translator
from pro_service.core.security import SecretBox
from pro_service.db.models import Payment, PromoCode, RequiredChannel, Review
from pro_service.db.uow import UowFactory
from pro_service.domain.enums import PromoKind
from pro_service.seed.seeder import seed
from pro_service.services.registry import Services
from pro_service.services.settings import SettingsService

pytestmark = pytest.mark.integration

ALLOWED_TAGS = {"b", "i", "u", "s", "code", "pre", "a", "tg-emoji", "blockquote", "tg-spoiler"}
ADMIN_ID = 1352529899


class TelegramHTML(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        assert tag in ALLOWED_TAGS, f"unsupported tag <{tag}>"
        self.stack.append(tag)

    def handle_endtag(self, tag: str) -> None:
        assert self.stack and self.stack[-1] == tag, f"unbalanced </{tag}>"
        self.stack.pop()


def check_html(text: str) -> None:
    parser = TelegramHTML()
    parser.feed(text)
    parser.close()
    assert not parser.stack, f"unclosed tags {parser.stack} in {text!r}"


class RecordingSession(BaseSession):
    def __init__(self) -> None:
        super().__init__()
        self.requests: list[TelegramMethod[Any]] = []
        self.ids = itertools.count(1000)
        self.member_status = "member"

    async def make_request(
        self,
        bot: Bot,
        method: TelegramMethod[Any],
        timeout: int | None = None,  # noqa: ASYNC109
    ) -> Any:
        self.requests.append(method)
        now = datetime.now(UTC)
        if isinstance(method, SendMessage | EditMessageText | SendPhoto):
            text = getattr(method, "text", None) or getattr(method, "caption", None) or ""
            check_html(text)
            markup = method.reply_markup
            if isinstance(markup, InlineKeyboardMarkup):
                for row in markup.inline_keyboard:
                    for button in row:
                        assert button.text.strip(), "empty button label"
                        if button.callback_data:
                            assert len(button.callback_data.encode()) <= 64, button.callback_data
            chat_id = int(getattr(method, "chat_id", 0) or 0)
            mid = getattr(method, "message_id", None) or next(self.ids)
            return Message(
                message_id=mid, date=now, chat=Chat(id=chat_id, type="private"), text=text
            )
        if isinstance(method, GetMe):
            return User(id=42, is_bot=True, first_name="Pro", username="pro_test_bot")
        if isinstance(method, GetChatMember):
            user = User(id=method.user_id, is_bot=False, first_name="x")
            if self.member_status == "left":
                return ChatMemberLeft(user=user)
            return ChatMemberMember(user=user)
        return True

    async def close(self) -> None:
        return None

    async def stream_content(self, *args: Any, **kwargs: Any) -> Any:  # pragma: no cover
        raise NotImplementedError

    def texts(self) -> list[str]:
        out = []
        for r in self.requests:
            if isinstance(r, SendMessage | EditMessageText):
                out.append(r.text)
            elif isinstance(r, SendPhoto):
                out.append(r.caption or "")
        return out

    def last_markup(self) -> InlineKeyboardMarkup:
        for r in reversed(self.requests):
            if isinstance(r, SendMessage | EditMessageText) and isinstance(
                r.reply_markup, InlineKeyboardMarkup
            ):
                return r.reply_markup
        raise AssertionError("no inline keyboard sent")

    def sent_to(self, chat_id: int) -> list[SendMessage | SendPhoto]:
        return [
            r
            for r in self.requests
            if isinstance(r, SendMessage | SendPhoto) and int(r.chat_id) == chat_id
        ]


class Harness:
    def __init__(self, services: Services, session: RecordingSession) -> None:
        self.services = services
        self.session = session
        self.bot = Bot(
            "42:TEST", session=session, default=DefaultBotProperties(parse_mode=ParseMode.HTML)
        )
        self.notifier = Notifier(self.bot, services)
        services.checkout.post_payment_hooks[:] = [self.notifier.on_payment]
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
        query = CallbackQuery(
            id=str(next(self.update_ids)),
            from_user=self.tg_user(uid, lang),
            chat_instance="ci",
            data=data,
            message=msg,
        )
        await self.dp.feed_update(
            self.bot, Update(update_id=next(self.update_ids), callback_query=query)
        )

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
) -> Harness:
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
    h.session.requests.clear()
    h.session.member_status = "member"
    async with uow_factory() as uow:
        await seed(uow, secret_box)
    return h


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

    # Browse → buy → pay (demo) → delivery.
    cats = await h.services.catalog.categories()
    ai = next(c for c in cats if c.category.slug == "ai")
    await h.click(uid, Cat(id=ai.category.id).pack(), lang=lang)
    labels = [b.text for row in h.session.last_markup().inline_keyboard for b in row]
    assert any("220" in label for label in labels)  # prices stay visible
    page = await h.services.catalog.products(category_id=ai.category.id)
    product = page.items[0].product
    await h.click(uid, Prod(id=product.id, cat=ai.category.id).pack(), lang=lang)
    await h.click(uid, Buy(id=product.id).pack(), lang=lang)
    async with h.services.container.uow() as uow:
        order_page, _ = await uow.orders.list_for_user(uid)
    order = order_page[0]
    assert t("order.choose_method", lang) in h.session.texts()[-1]
    await h.click(uid, Ord(id=order.id, a="pm").pack(), lang=lang)
    assert "TEST" in h.session.texts()[-1] or "ТЕСТ" in h.session.texts()[-1]
    async with h.services.container.uow() as uow:
        payment = (
            await uow.session.execute(select(Payment).where(Payment.order_id == order.id))
        ).scalar_one()
    h.session.requests.clear()
    await h.click(uid, Pay(id=payment.id, a="c").pack(), lang=lang)
    delivery = [
        r for r in h.session.sent_to(uid) if isinstance(r, SendMessage) and r.protect_content
    ]
    assert delivery and "proservice.test" in delivery[0].text
    assert any(int(r.chat_id) == ADMIN_ID for r in h.session.sent_to(ADMIN_ID))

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
    await h.message(ADMIN_ID, "/start", lang="ru")  # create admin user row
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
    assert t("lang.changed", "en") in h.session.texts()[-1]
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
