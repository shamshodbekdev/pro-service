from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import urlencode

import fakeredis.aioredis
import httpx
import pytest
from aiogram import Bot
from asgi_lifespan import LifespanManager

from pro_service.api.app import create_app
from pro_service.bitrefill.client import BitrefillClient
from pro_service.bitrefill.keys import BitrefillKeys
from pro_service.core.config import Settings
from pro_service.core.container import Container
from pro_service.core.i18n import get_translator
from pro_service.core.security import SecretBox, sign_init_data
from pro_service.db.models import PaymentCard, PromoCode
from pro_service.db.uow import UowFactory
from pro_service.domain.enums import CardType, PromoKind
from pro_service.seed.seeder import seed
from pro_service.services.accounts import TelegramProfile
from pro_service.services.registry import Services
from pro_service.services.settings import SettingsService

from .conftest import BITREFILL_URL, no_sleep
from .support import JPEG_BYTES, RecordingSession

SUPER = 6586600123
CARD = "9860123412345678"

pytestmark = pytest.mark.integration


def init_data(settings: Settings, uid: int, *, age: int = 0, lang: str = "uz") -> str:
    fields = {
        "auth_date": str(int(time.time()) - age),
        "query_id": "AAH",
        "user": json.dumps({"id": uid, "first_name": f"User{uid}", "language_code": lang}),
    }
    fields["hash"] = sign_init_data(fields, settings.bot_token.get_secret_value())
    return urlencode(fields)


class Api:
    def __init__(
        self,
        client: httpx.AsyncClient,
        settings: Settings,
        services: Services,
        session: RecordingSession,
    ) -> None:
        self.client = client
        self.settings = settings
        self.services = services
        self.session = session

    def auth(self, uid: int, **kw: Any) -> dict[str, str]:
        return {"Authorization": f"tma {init_data(self.settings, uid, **kw)}"}

    async def get(self, path: str, uid: int | None = None, **kw: Any) -> httpx.Response:
        headers = self.auth(uid) if uid else {}
        headers.update(kw.pop("headers", {}))
        return await self.client.get(path, headers=headers, **kw)

    async def post(self, path: str, uid: int, json: Any = None, **kw: Any) -> httpx.Response:
        headers = self.auth(uid)
        headers.update(kw.pop("headers", {}))
        return await self.client.post(path, headers=headers, json=json, **kw)

    async def patch(self, path: str, uid: int, json: Any = None) -> httpx.Response:
        return await self.client.patch(path, headers=self.auth(uid), json=json)

    async def upload(
        self, order_id: int, uid: int, data: bytes = JPEG_BYTES, name: str = "chek.jpg"
    ) -> httpx.Response:
        return await self.client.post(
            f"/api/v1/orders/{order_id}/receipt",
            headers=self.auth(uid),
            files={"file": (name, data, "application/octet-stream")},
        )

    async def register(self, uid: int) -> None:
        await self.services.accounts.touch(TelegramProfile(id=uid, first_name=f"User{uid}"))
        await self.services.accounts.set_language(uid, "uz")
        await self.services.accounts.register(uid, full_name="Test User", phone="998901112233")


@pytest.fixture
async def api(
    telegram_factory: Any,
    clean_db: None,
    db_engine: Any,
    session_factory: Any,
    uow_factory: UowFactory,
    settings: Settings,
    secret_box: SecretBox,
) -> AsyncIterator[Api]:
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
    async with uow_factory() as uow:
        await seed(uow, secret_box)
        uow.cards.add(
            PaymentCard(
                number=CARD,
                holder_name="SHOP OWNER",
                card_type=CardType.HUMO,
                bank="Bank",
                is_primary=True,
                is_active=True,
            )
        )
        await uow.commit()
    keys = BitrefillKeys(
        uow_factory,
        secret_box,
        settings,
        ttl=0,
        client_factory=lambda key: BitrefillClient(key, base_url=BITREFILL_URL, sleep=no_sleep),
    )
    services = Services.build(container, keys=keys, telegram_factory=telegram_factory)
    session = RecordingSession()
    bot = Bot("42:TEST", session=session)
    app = create_app(settings, services=services, bot=bot)
    async with (
        LifespanManager(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client,
    ):
        yield Api(client, settings, services, session)


async def test_health_and_config(api: Api) -> None:
    r = await api.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert r.headers["x-request-id"]
    r = await api.get("/api/v1/config")
    body = r.json()
    assert "test_mode" not in body and "payment_methods" not in body
    assert body["bot_username"] == "pro_test_bot"
    assert body["order_expiry_minutes"] == 30 and body["receipt_max_bytes"] == 10 * 1024 * 1024
    assert body["payment_instructions"]


async def test_failed_logins_are_limited_per_address(api: Api) -> None:
    bad = {"Authorization": "tma auth_date=1&hash=deadbeef", "X-Forwarded-For": "203.0.113.9"}
    codes = [(await api.client.get("/api/v1/me", headers=bad)).status_code for _ in range(31)]
    assert codes[:30] == [401] * 30 and codes[30] == 429
    other = {**bad, "X-Forwarded-For": "198.51.100.7"}
    r = await api.client.get("/api/v1/me", headers=other)
    assert r.status_code == 401
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["referrer-policy"] == "no-referrer"
    # A valid user is never affected by someone else's failures.
    assert (await api.get("/api/v1/me", 321)).status_code == 200


async def test_auth_is_required_and_validated(api: Api) -> None:
    assert (await api.get("/api/v1/me")).status_code == 401
    bad = {"Authorization": "tma auth_date=1&hash=deadbeef"}
    r = await api.client.get("/api/v1/me", headers=bad)
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "unauthorized"
    stale = await api.client.get("/api/v1/me", headers=api.auth(1, age=90_000))
    assert stale.status_code == 401
    r = await api.get("/api/v1/me", 321)
    assert r.status_code == 200
    assert r.json()["registered"] is False
    r = await api.get("/api/v1/profile", 321, headers={"Accept-Language": "ru"})
    assert r.status_code == 403
    assert r.json()["error"] == {
        "code": "not_registered",
        "message": get_translator().t("errors.not_registered", "ru"),
    }


async def test_catalog_endpoints(api: Api) -> None:
    await api.register(10)
    cats = (await api.get("/api/v1/categories", 10)).json()
    assert {c["slug"]: c["product_count"] for c in cats}["ai"] == 12
    page = (await api.get("/api/v1/products", 10, params={"per_page": 5})).json()
    assert page["total"] == 31 and len(page["items"]) == 5 and page["pages"] == 7
    found = (await api.get("/api/v1/products", 10, params={"q": "capcut"})).json()
    assert found["total"] == 3
    popular = (await api.get("/api/v1/products", 10, params={"popular": True})).json()
    assert all(p["is_popular"] for p in popular["items"])
    by_service = (await api.get("/api/v1/products", 10, params={"service": "icloud"})).json()
    assert by_service["total"] == 4
    pid = found["items"][0]["id"]
    product = (await api.get(f"/api/v1/products/{pid}", 10)).json()
    assert product["service_name"] == "CapCut" and product["in_stock"]
    variants = (await api.get(f"/api/v1/products/{pid}/variants", 10)).json()
    assert [v["duration_days"] for v in variants] == [30, 180, 365]
    assert len((await api.get("/api/v1/banners", 10)).json()) == 3
    services = (await api.get("/api/v1/reviews/services", 10)).json()
    assert any(s["service"] == "canva" for s in services)
    assert (await api.get("/api/v1/products/999999", 10)).status_code == 404


async def test_purchase_with_card_transfer_and_receipt(api: Api) -> None:
    await api.register(20)
    products = (await api.get("/api/v1/products", 20, params={"q": "Canva Edu"})).json()["items"]
    pid = products[0]["id"]
    async with api.services.container.uow() as uow:
        uow.session.add(PromoCode(code="API10", kind=PromoKind.PERCENT, value=10))
        await uow.commit()
    quote = (await api.post("/api/v1/promo/quote", 20, {"product_id": pid, "code": "api10"})).json()
    assert quote["discount"] == 1_000_000

    r = await api.post("/api/v1/orders", 20, {"product_id": pid, "auto_renew": True})
    assert r.status_code == 201
    order = r.json()
    assert order["status"] == "awaiting_payment" and order["public_id"] == f"BOT-{order['id']}"
    assert order["card"] == {
        "number": CARD,
        "holder_name": "SHOP OWNER",
        "card_type": "humo",
        "bank": "Bank",
    }
    order = (await api.post(f"/api/v1/orders/{order['id']}/promo", 20, {"code": "API10"})).json()
    assert order["promo_code"] == "API10" and order["total"] == 9_000_000
    bad = await api.post(
        f"/api/v1/orders/{order['id']}/promo",
        20,
        {"code": "NOPE"},
        headers={"Accept-Language": "en"},
    )
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "promo_invalid"

    # Only real images or PDFs, never someone else's order.
    fake = await api.upload(order["id"], 20, b"<html>not an image</html>", "x.jpg")
    assert fake.status_code == 422 and fake.json()["error"]["code"] == "receipt_invalid"
    assert (await api.upload(order["id"], 21)).status_code in (403, 404)
    big = await api.upload(order["id"], 20, JPEG_BYTES + b"\0" * (10 * 1024 * 1024))
    assert big.status_code == 422 and big.json()["error"]["code"] == "receipt_too_large"

    api.session.requests.clear()
    uploaded = await api.upload(order["id"], 20)
    assert uploaded.status_code == 200
    order = uploaded.json()
    assert order["status"] == "pending_review" and order["card"] is None
    assert order["receipt"]["status"] == "pending" and order["receipt"]["kind"] == "photo"
    # Admins got the receipt in the bot (the file is uploaded, not re-used).
    assert any(type(r).__name__ == "SendPhoto" for r in api.session.requests)
    assert (await api.post(f"/api/v1/orders/{order['id']}/cancel", 20)).status_code == 409

    queue = (await api.get("/api/v1/admin/payments", SUPER)).json()
    assert queue["total"] == 1 and queue["items"][0]["order"]["id"] == order["id"]
    receipt_id = queue["items"][0]["receipt"]["id"]
    # Receipts are not in the public media folder.
    stored = queue["items"][0]["receipt"]
    assert stored["has_file"]
    async with api.services.container.uow() as uow:
        from pro_service.db.models import Receipt

        row = await uow.session.get(Receipt, receipt_id)
    assert row is not None and row.file_path
    assert (await api.get(f"/api/media/{row.file_path}")).status_code == 404
    file = await api.get(f"/api/v1/admin/receipts/{receipt_id}/file", SUPER)
    assert file.status_code == 200 and file.content == JPEG_BYTES
    assert file.headers["content-type"] == "image/jpeg"
    assert (await api.get(f"/api/v1/admin/receipts/{receipt_id}/file", 20)).status_code == 403

    decision = (await api.post(f"/api/v1/admin/orders/{order['id']}/approve", SUPER)).json()
    assert decision["handled"] and decision["order"]["status"] == "delivered"
    again = (await api.post(f"/api/v1/admin/orders/{order['id']}/approve", SUPER)).json()
    assert not again["handled"] and again["reviewer_id"] == SUPER
    # The same notifications as the bot flow went out (delivery to the user).
    assert any(getattr(r, "protect_content", False) for r in api.session.requests)
    assert (await api.get("/api/v1/admin/payments", SUPER)).json()["total"] == 0
    history = (await api.get("/api/v1/admin/payments", SUPER, params={"status": "history"})).json()
    assert history["items"][0]["receipt"]["status"] == "approved"

    creds = (await api.get(f"/api/v1/orders/{order['id']}/credentials", 20)).json()
    assert "proservice.test" in creds["credentials"] and "test_mode" not in creds
    by_public = (await api.get(f"/api/v1/orders/BOT-{order['id']}", 20)).json()
    assert by_public["id"] == order["id"]
    assert (await api.get(f"/api/v1/orders/{order['id']}", 999)).status_code in (403, 404)

    history = (await api.get("/api/v1/orders", 20, params={"status": "delivered"})).json()
    assert history["total"] == 1
    subs = (await api.get("/api/v1/subscriptions", 20)).json()
    assert len(subs) == 1 and subs[0]["auto_renew"] is True and subs[0]["days_left"] == 365
    subs = (
        await api.patch(f"/api/v1/subscriptions/{subs[0]['id']}", 20, {"auto_renew": False})
    ).json()
    assert subs[0]["auto_renew"] is False
    renewal = (await api.post(f"/api/v1/subscriptions/{subs[0]['id']}/renew", 20)).json()
    assert renewal["is_renewal"] is True and renewal["status"] == "awaiting_payment"
    cancelled = (await api.post(f"/api/v1/orders/{renewal['id']}/cancel", 20)).json()
    assert cancelled["status"] == "cancelled"

    reviewable = (await api.get("/api/v1/reviews/reviewable", 20)).json()
    assert [o["id"] for o in reviewable] == [order["id"]]
    review = await api.post(
        "/api/v1/reviews", 20, {"order_id": order["id"], "rating": 5, "text": "Zo'r"}
    )
    assert review.status_code == 201
    assert (
        await api.post("/api/v1/reviews", 20, {"order_id": order["id"], "rating": 5})
    ).status_code == 409

    profile = (await api.get("/api/v1/profile", 20)).json()
    assert profile["purchases"] == 1 and profile["spent"] == 9_000_000


async def test_referral_tickets_language_and_webhooks(api: Api) -> None:
    await api.register(30)
    await api.register(31)
    ref = (await api.get("/api/v1/referral", 30)).json()
    assert ref["link"].endswith("start=ref_30")
    assert ref["contest"]["prizes"][0]["place"] == 1
    msgs = (await api.post("/api/v1/tickets/messages", 30, {"text": "Yordam kerak"})).json()
    assert msgs[0]["sender"] == "user"
    tickets = (await api.get("/api/v1/tickets", 30)).json()
    assert len(tickets) == 1
    assert (await api.get(f"/api/v1/tickets/{tickets[0]['id']}/messages", 31)).status_code == 404
    me = (await api.patch("/api/v1/me", 30, {"language": "en"})).json()
    assert me["language"] == "en"
    assert (await api.patch("/api/v1/me", 30, {"language": "de"})).status_code == 422
    assert (await api.post("/api/webhooks/payme", 30)).status_code == 503


async def test_rate_limit(api: Api) -> None:
    await api.register(40)
    pid = (await api.get("/api/v1/products", 40)).json()["items"][0]["id"]
    codes = [
        (await api.post("/api/v1/promo/quote", 40, {"product_id": pid, "code": "X"})).status_code
        for _ in range(11)
    ]
    assert codes[-1] == 429 and 429 not in codes[:10]
