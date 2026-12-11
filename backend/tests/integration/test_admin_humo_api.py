"""Admin API: pricing page, HUMO connect wizard (fake Telegram), queue, CSV and permissions."""

from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import pytest
from humo_auto_pay import HumoAutoPay
from sqlalchemy import select
from telethon import errors as tg_errors
from telethon.sessions import StringSession

from pro_service.db.models import AuditLog, HumoAccount, PaymentCard
from pro_service.domain.enums import CardType

from .test_api import SUPER, Api, api  # noqa: F401  (fixture)

pytestmark = pytest.mark.integration

ADMIN_ID = 70
SECRET_SESSION = "1AgAOMTQ5LjE1NC4xNjcuNTEBu-secret-session-string"


@dataclass
class Script:
    """What the fake Telegram account does, and what it was asked."""

    code_error: Exception | None = None
    password: str | None = None  # 2FA enabled when set
    send_error: Exception | None = None
    bot_messages: int = 3
    calls: list[str] = field(default_factory=list)


class FakeClient:
    def __init__(self, script: Script, session: str) -> None:
        self.script = script
        self.session = SimpleNamespace(save=lambda: SECRET_SESSION)
        self.started_with = session

    async def connect(self) -> None:
        self.script.calls.append("connect")

    async def disconnect(self) -> None:
        self.script.calls.append("disconnect")

    async def send_code_request(self, phone: str) -> Any:
        self.script.calls.append(f"send_code:{phone}")
        if self.script.send_error:
            raise self.script.send_error
        return SimpleNamespace(phone_code_hash="hash-1", type=SimpleNamespace())

    async def sign_in(self, *args: Any, **kwargs: Any) -> Any:
        if "password" in kwargs:
            self.script.calls.append("sign_in:password")
            if kwargs["password"] != self.script.password:
                raise tg_errors.PasswordHashInvalidError(request=None)
            return None
        self.script.calls.append(f"sign_in:code:{kwargs.get('code')}")
        if self.script.code_error:
            error, self.script.code_error = self.script.code_error, None
            raise error
        if self.script.password:
            raise tg_errors.SessionPasswordNeededError(request=None)
        return None

    async def get_me(self) -> Any:
        return SimpleNamespace(id=777, first_name="Shop", last_name="", username="shop_owner")

    async def get_entity(self, entity: str) -> Any:
        return SimpleNamespace(username=entity.lstrip("@"))

    async def get_messages(self, entity: Any, limit: int = 1) -> Any:
        return [object()] * min(limit, self.script.bot_messages)

    async def log_out(self) -> bool:
        self.script.calls.append("log_out")
        return True


@pytest.fixture
def script() -> Script:
    return Script()


@pytest.fixture
def telegram_factory(script: Script) -> Any:
    return lambda session, api_id, api_hash: FakeClient(script, session)


START = {"api_id": 123456, "api_hash": "a" * 32, "phone": "+998 90 123-45-67"}


async def connect(api: Api, script: Script) -> dict[str, Any]:
    r = await api.post("/api/v1/admin/humo/login/start", SUPER, START)
    assert r.status_code == 200 and r.json()["step"] == "code"
    r = await api.post("/api/v1/admin/humo/login/code", SUPER, {"code": "12345"})
    if script.password:
        assert r.json()["step"] == "password"
        r = await api.post(
            "/api/v1/admin/humo/login/password", SUPER, {"password": script.password}
        )
    assert r.status_code == 200, r.text
    return r.json()


async def test_humo_section_is_super_admin_only(api: Api) -> None:
    await api.register(ADMIN_ID)
    made = await api.client.put(
        "/api/v1/admin/admins", headers=api.auth(SUPER), json={"user_id": ADMIN_ID, "role": "admin"}
    )
    assert made.status_code == 200, made.text
    for method, path in [
        ("get", "/api/v1/admin/humo"),
        ("post", "/api/v1/admin/humo/login/start"),
        ("post", "/api/v1/admin/humo/disconnect"),
        ("post", "/api/v1/admin/humo/parse"),
        ("post", "/api/v1/admin/pricing/reprice"),
    ]:
        r = await getattr(api.client, method)(
            path, headers=api.auth(ADMIN_ID), **({"json": {}} if method == "post" else {})
        )
        assert r.status_code == 403, path
    # Regular admins work the unmatched queue and the pricing table.
    assert (await api.get("/api/v1/admin/humo/transactions", ADMIN_ID)).status_code == 200
    assert (await api.get("/api/v1/admin/pricing", ADMIN_ID)).status_code == 200
    assert (await api.get("/api/v1/admin/humo", 5)).status_code == 403


async def test_connect_wizard_with_2fa_keeps_secrets_out(api: Api, script: Script) -> None:
    script.password = "cloud-pass"
    script.code_error = tg_errors.PhoneCodeInvalidError(request=None)
    r = await api.post("/api/v1/admin/humo/login/start", SUPER, START)
    assert r.json()["step"] == "code"
    status = (await api.get("/api/v1/admin/humo", SUPER)).json()
    assert status["login_step"] == "code" and not status["connected"]
    bad = await api.post("/api/v1/admin/humo/login/code", SUPER, {"code": "11111"})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "humo_code_invalid"
    step = (await api.post("/api/v1/admin/humo/login/code", SUPER, {"code": "12345"})).json()
    assert step["step"] == "password"
    wrong = await api.post("/api/v1/admin/humo/login/password", SUPER, {"password": "nope"})
    assert wrong.json()["error"]["code"] == "humo_password_invalid"
    done = (
        await api.post("/api/v1/admin/humo/login/password", SUPER, {"password": "cloud-pass"})
    ).json()
    assert done == {
        "step": "done",
        "account_name": "Shop (@shop_owner)",
        "bot_dialog": True,
        "code_via": "",
    }
    status = (await api.get("/api/v1/admin/humo", SUPER)).json()
    assert status["connected"] and status["phone_masked"].endswith("67")
    assert "123-45" not in status["phone_masked"]

    async with api.services.container.uow() as uow:
        account = (await uow.session.execute(select(HumoAccount))).scalar_one()
        audit = (await uow.session.execute(select(AuditLog))).scalars().all()
    # The session and api_hash are encrypted; the 2FA password is stored nowhere.
    assert SECRET_SESSION.encode() not in account.session_enc
    assert api.services.container.secret_box.decrypt(account.session_enc) == SECRET_SESSION
    dump = repr([(a.action, a.data) for a in audit])
    for secret in (SECRET_SESSION, "cloud-pass", "a" * 32, "12345", "123-45-67"):
        assert secret not in dump
    assert any(a.action == "humo.connect" for a in audit)
    redis = api.services.container.redis
    assert not await redis.exists("ps:humo:login")  # the half-finished login is gone

    # Disconnect logs the session out of Telegram and wipes it.
    out = (await api.post("/api/v1/admin/humo/disconnect", SUPER)).json()
    assert not out["connected"] and "log_out" in script.calls
    async with api.services.container.uow() as uow:
        assert (await uow.session.execute(select(HumoAccount))).scalar_one_or_none() is None


@pytest.mark.parametrize(
    ("error", "status", "code", "extra"),
    [
        (tg_errors.FloodWaitError(request=None, capture=73), 409, "humo_flood_wait", "73"),
        (tg_errors.PhoneNumberBannedError(request=None), 409, "humo_phone_banned", None),
        (tg_errors.PhoneNumberInvalidError(request=None), 422, "humo_phone_invalid", None),
        (tg_errors.ApiIdInvalidError(request=None), 422, "humo_api_invalid", None),
        (ConnectionError("down"), 409, "humo_network", None),
    ],
)
async def test_wizard_errors_are_explained(
    api: Api, script: Script, error: Exception, status: int, code: str, extra: str | None
) -> None:
    script.send_error = error
    r = await api.post("/api/v1/admin/humo/login/start", SUPER, START)
    assert r.status_code == status and r.json()["error"]["code"] == code
    if extra:
        assert extra in r.json()["error"]["message"]
    assert "disconnect" in script.calls  # the client is always closed


async def test_expired_code_and_wrong_order(api: Api, script: Script) -> None:
    r = await api.post("/api/v1/admin/humo/login/code", SUPER, {"code": "12345"})
    assert r.json()["error"]["code"] == "humo_login_expired"
    await api.post("/api/v1/admin/humo/login/start", SUPER, START)
    r = await api.post("/api/v1/admin/humo/login/password", SUPER, {"password": "x"})
    assert r.json()["error"]["code"] == "humo_login_step"
    script.code_error = tg_errors.PhoneCodeExpiredError(request=None)
    r = await api.post("/api/v1/admin/humo/login/code", SUPER, {"code": "12345"})
    assert r.json()["error"]["code"] == "humo_code_expired"
    assert (await api.post("/api/v1/admin/humo/login/cancel", SUPER)).status_code == 204
    assert (await api.get("/api/v1/admin/humo", SUPER)).json()["login_step"] is None


async def test_restart_check_bot_and_parse(api: Api, script: Script) -> None:
    await connect(api, script)
    script.bot_messages = 0
    check = (await api.get("/api/v1/admin/humo/check-bot", SUPER)).json()
    assert check["reachable"] and not check["has_dialog"]
    restarted = await api.post("/api/v1/admin/humo/restart", SUPER)
    assert restarted.status_code == 200
    redis = api.services.container.redis
    assert await redis.lrange("ps:humo:cmd", 0, -1) == ["restart"]

    async with api.services.container.uow() as uow:
        card = (await uow.session.execute(select(PaymentCard))).scalar_one()
        card.auto_enabled = True
        await uow.commit()
    text = "🎉 To'ldirish\n➕ 45.017,00 UZS\n📍 P2P\n💳 HUMOCARD *5678\n🕓 15:55 11.12.2026"
    parsed = (await api.post("/api/v1/admin/humo/parse", SUPER, {"text": text})).json()
    assert parsed["recognised"] and parsed["amount"] == 4_501_700
    assert parsed["card_watched"] and parsed["counts_as_payment"]
    assert parsed["would_match"] is None
    junk = (await api.post("/api/v1/admin/humo/parse", SUPER, {"text": "salom"})).json()
    assert not junk["counts_as_payment"]


async def test_unmatched_queue_attach_and_csv(api: Api) -> None:
    services = api.services
    async with services.container.uow() as uow:
        card = (await uow.session.execute(select(PaymentCard))).scalar_one()
        card.auto_enabled = True
        await uow.commit()
    await services.humo_board.write(state="connected", account="Shop", cards=1)
    await services.container.runtime.update({"payment_mode": "auto_receipt"}, admin_id=SUPER)
    await api.register(50)
    products = (await api.get("/api/v1/products", 50, params={"q": "capcut"})).json()["items"]
    order = (await api.post("/api/v1/orders", 50, {"product_id": products[0]["id"]})).json()
    assert order["pay_flow"] == "auto" and order["receipts_allowed"] is not None
    assert order["amount_due"] > order["total"]

    lib = HumoAutoPay(1, "0" * 32, session_name=StringSession(), cards=["5678"])
    whole = order["total"] // 100
    text = (
        f"🎉 To'ldirish\n➕ {whole:,}".replace(",", ".")
        + ",00 UZS\n📍 P2P\n💳 HUMOCARD *5678\n🕓 15:55 11.12.2026"
    )
    tx = await lib.process_text(text, message_id=5)
    tx_id = await services.humo.store(tx, account_key="777")
    assert tx_id is not None
    result = await services.humo.process(tx_id)
    assert result is not None and result.tx.reason == "wrong_amount"

    page = (
        await api.get("/api/v1/admin/humo/transactions", SUPER, params={"status": "unmatched"})
    ).json()
    assert page["total"] == 1 and page["items"][0]["suggested_order_id"] == order["id"]
    counters = (await api.get("/api/v1/admin/counters", SUPER)).json()
    assert counters["humo_unmatched"] == 1

    csv = await api.get("/api/v1/admin/humo/transactions.csv", SUPER)
    assert csv.status_code == 200 and csv.headers["content-type"].startswith("text/csv")
    assert "wrong_amount" in csv.text and "5678" in csv.text

    attached = await api.post(
        f"/api/v1/admin/humo/transactions/{tx_id}/attach", SUPER, {"order": f"BOT-{order['id']}"}
    )
    assert attached.status_code == 200 and attached.json()["handled"]
    paid = (await api.get(f"/api/v1/orders/{order['id']}", 50)).json()
    assert paid["status"] in {"paid", "delivered"}
    again = await api.post(
        f"/api/v1/admin/humo/transactions/{tx_id}/dismiss", SUPER, {"status": "ignored"}
    )
    assert again.json()["handled"] is False


async def test_pricing_page_and_card_flags(api: Api) -> None:
    await api.patch(
        "/api/v1/admin/settings",
        SUPER,
        {"fx_mode": "manual", "fx_manual_rates": {"USD": 12_000}, "price_rounding": 1000},
    )
    page = (await api.get("/api/v1/admin/pricing", SUPER)).json()
    assert page["rates"]["source"] == "manual" and float(page["rates"]["rates"]["USD"]) == 12000
    row = page["rows"][0]
    preview = await api.post(
        f"/api/v1/admin/pricing/{row['id']}/preview",
        SUPER,
        {"mode": "markup", "markup_percent": 30, "cost": "4", "cost_currency": "USD"},
    )
    # 4 $ × 12 000 = 48 000 so'm, +30 % = 62 400, rounded up to 1 000 → 63 000
    assert preview.status_code == 200 and preview.json()["price"] == 63_000_00
    assert preview.json()["profit"] == 15_000_00
    saved = await api.client.put(
        f"/api/v1/admin/pricing/{row['id']}",
        headers=api.auth(SUPER),
        json={"mode": "manual", "price": 1_00, "cost": "4", "cost_currency": "USD"},
    )
    assert saved.status_code == 422
    assert saved.json()["error"]["code"] == "price_below_min_profit"
    saved = await api.client.put(
        f"/api/v1/admin/pricing/{row['id']}",
        headers=api.auth(SUPER),
        json={"mode": "markup", "markup_percent": 30, "cost": "4", "cost_currency": "USD"},
    )
    assert saved.status_code == 200, saved.text
    history = (await api.get(f"/api/v1/admin/pricing/{row['id']}/history", SUPER)).json()
    assert history[0]["price"] == 63_000_00 and history[0]["admin_id"] == SUPER

    created = await api.post(
        "/api/v1/admin/cards",
        SUPER,
        {
            "number": "9860 0000 1111 2222",
            "holder_name": "SHOP OWNER",
            "card_type": "humo",
            "label": "Kassa",
            "auto_enabled": True,
        },
    )
    assert created.status_code in (200, 201), created.text
    body = created.json()
    assert body["label"] == "Kassa" and body["auto_enabled"] and "1111" not in body["masked"]
    dup = await api.post(
        "/api/v1/admin/cards",
        SUPER,
        {
            "number": "8600 3333 4444 2222",
            "holder_name": "X",
            "card_type": "uzcard",
            "auto_enabled": True,
        },
    )
    assert dup.status_code == 422
    assert CardType.HUMO.value == "humo"
