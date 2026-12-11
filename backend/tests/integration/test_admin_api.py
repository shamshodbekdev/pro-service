from __future__ import annotations

from typing import Any

import pytest
from aiogram import Bot
from aiogram.methods import SendMessage
from sqlalchemy import select

from pro_service.bot.broadcaster import Broadcaster
from pro_service.db.models import Order, Subscription
from pro_service.domain.enums import OrderStatus, SubscriptionStatus

from .conftest import BITREFILL_URL
from .support import RecordingSession
from .test_api import Api, api  # noqa: F401  (fixture)

pytestmark = pytest.mark.integration

SUPER = 6586600123
BUYER = 50
OTHER = 51


async def buy(api: Api, uid: int, query: str = "Canva Edu") -> dict[str, Any]:
    pid = (await api.get("/api/v1/products", uid, params={"q": query})).json()["items"][0]["id"]
    order = (await api.post("/api/v1/orders", uid, {"product_id": pid, "auto_renew": True})).json()
    assert (await api.upload(order["id"], uid)).status_code == 200
    decision = (await api.post(f"/api/v1/admin/orders/{order['id']}/approve", SUPER)).json()
    assert decision["handled"]
    done: dict[str, Any] = (await api.get(f"/api/v1/orders/{order['id']}", uid)).json()
    return done


async def test_roles_guard_the_admin_api(api: Api) -> None:
    await api.register(BUYER)
    assert (await api.get("/api/v1/admin/dashboard", BUYER)).status_code == 403
    assert (await api.get("/api/v1/admin/dashboard")).status_code == 401
    assert (await api.get("/api/v1/admin/dashboard", SUPER)).status_code == 200

    # A support agent reads but cannot change the catalog or manage admins.
    r = await api.client.put(
        "/api/v1/admin/admins", headers=api.auth(SUPER), json={"user_id": BUYER, "role": "support"}
    )
    assert r.status_code == 200
    assert any(a["user_id"] == BUYER and a["role"] == "support" for a in r.json())
    assert (await api.get("/api/v1/admin/orders", BUYER)).status_code == 200
    assert (await api.patch("/api/v1/admin/products/1", BUYER, {"price": 1})).status_code == 403
    assert (await api.get("/api/v1/admin/admins", BUYER)).status_code == 403
    r = await api.client.put(
        "/api/v1/admin/admins", headers=api.auth(SUPER), json={"user_id": SUPER, "role": None}
    )
    assert r.status_code == 403  # super admins come from the environment
    r = await api.client.put(
        "/api/v1/admin/admins", headers=api.auth(SUPER), json={"user_id": 999_999, "role": "admin"}
    )
    assert r.status_code == 404
    r = await api.client.put(
        "/api/v1/admin/admins", headers=api.auth(SUPER), json={"user_id": BUYER, "role": None}
    )
    assert all(a["user_id"] != BUYER for a in r.json())


async def test_dashboard_orders_refund_and_manual_delivery(api: Api) -> None:
    await api.register(BUYER)
    first = await buy(api, BUYER)
    second = await buy(api, BUYER, "ChatGPT")

    d = (await api.get("/api/v1/admin/dashboard", SUPER)).json()
    assert d["orders_today"] == 2 and d["revenue_today"] == first["total"] + second["total"]
    assert "test_mode" not in d and len(d["days"]) == 14
    assert d["pending_review"] == 0 and d["bitrefill_balance"] is None
    assert d["top_products"][0]["revenue"] >= d["top_products"][-1]["revenue"]

    page = (await api.get("/api/v1/admin/orders", SUPER, params={"q": f"BOT-{first['id']}"})).json()
    assert [o["id"] for o in page["items"]] == [first["id"]]
    by_user = (await api.get("/api/v1/admin/orders", SUPER, params={"q": str(BUYER)})).json()
    assert by_user["total"] == 2
    detail = (await api.get(f"/api/v1/admin/orders/{first['id']}", SUPER)).json()
    assert detail["payments"][0]["status"] == "succeeded"

    refunded = (
        await api.post(f"/api/v1/admin/orders/{first['id']}/refund", SUPER, {"note": "Mijoz"})
    ).json()
    assert refunded["status"] == "refunded" and refunded["admin_note"] == "Mijoz"
    again = await api.post(f"/api/v1/admin/orders/{first['id']}/refund", SUPER, {})
    assert again.status_code == 409
    async with api.services.container.uow() as uow:
        sub = (
            await uow.session.execute(
                select(Subscription).where(Subscription.order_id == first["id"])
            )
        ).scalar_one()
        assert sub.status is SubscriptionStatus.CANCELLED

    # Manual delivery of a paid order (stock ran out in live mode).
    async with api.services.container.uow() as uow:
        order = await uow.session.get(Order, second["id"])
        assert order is not None
        order.status = OrderStatus.PAID
        await uow.commit()
    api.session.requests.clear()
    delivered = (
        await api.post(
            f"/api/v1/admin/orders/{second['id']}/deliver", SUPER, {"credentials": "login: a@b.c"}
        )
    ).json()
    assert delivered["status"] == "delivered"
    sent = [r for r in api.session.requests if isinstance(r, SendMessage)]
    assert any(r.protect_content and "a@b.c" in r.text for r in sent)
    assert (
        await api.post(f"/api/v1/admin/orders/{second['id']}/deliver", SUPER, {"credentials": "x"})
    ).status_code == 409

    pending = (
        await api.post("/api/v1/orders", BUYER, {"product_id": first["product"]["id"]})
    ).json()
    cancelled = (await api.post(f"/api/v1/admin/orders/{pending['id']}/cancel", SUPER)).json()
    assert cancelled["status"] == "cancelled"
    noted = await api.client.put(
        f"/api/v1/admin/orders/{pending['id']}/note", headers=api.auth(SUPER), json={"note": "ok"}
    )
    assert noted.json()["admin_note"] == "ok"


async def test_catalog_management(api: Api) -> None:
    products = (await api.get("/api/v1/admin/products", SUPER)).json()
    p = products[0]
    changed = (
        await api.patch(
            f"/api/v1/admin/products/{p['id']}",
            SUPER,
            {"price": 123_00, "is_popular": True, "clear_old_price": True},
        )
    ).json()
    assert changed["price"] == 123_00 and changed["old_price"] is None and changed["is_popular"]

    stock = (
        await api.post(
            f"/api/v1/admin/products/{p['id']}/stock", SUPER, {"lines": ["new-1", "new-2", "new-1"]}
        )
    ).json()
    assert stock["added"] == 2 and stock["duplicates"] == 1
    assert stock["stock"] == p["stock"] + 2

    body = {
        "slug": "test-product",
        "category_id": p["category_id"],
        "service": "canva",
        "name": {"uz": "Test", "ru": "Тест", "en": "Test"},
        "duration_days": 30,
        "price": 10_000_00,
    }
    created = await api.post("/api/v1/admin/products", SUPER, body)
    assert created.status_code == 201 and created.json()["stock"] == 0
    assert (await api.post("/api/v1/admin/products", SUPER, body)).status_code == 409

    cats = (await api.get("/api/v1/admin/categories", SUPER)).json()
    off = (
        await api.patch(f"/api/v1/admin/categories/{cats[0]['id']}", SUPER, {"is_active": False})
    ).json()
    assert off["is_active"] is False
    public = (await api.get("/api/v1/categories", SUPER)).json()
    assert cats[0]["id"] not in [c["id"] for c in public]


async def test_users_promos_banners_and_settings(api: Api) -> None:
    await api.register(BUYER)
    await api.register(OTHER)
    found = (await api.get("/api/v1/admin/users", SUPER, params={"q": str(BUYER)})).json()
    assert [u["id"] for u in found["items"]] == [BUYER]
    banned = (await api.post(f"/api/v1/admin/users/{OTHER}/ban", SUPER, {"banned": True})).json()
    assert banned["is_banned"] is True
    assert (await api.get("/api/v1/me", OTHER)).status_code == 403
    assert (
        await api.post(f"/api/v1/admin/users/{SUPER}/ban", SUPER, {"banned": True})
    ).status_code == 403
    pts = (
        await api.post(f"/api/v1/admin/users/{BUYER}/points", SUPER, {"delta": 5, "note": "bonus"})
    ).json()
    assert pts["points"] == 5
    detail = (await api.get(f"/api/v1/admin/users/{BUYER}", SUPER)).json()
    assert detail["role"] is None and detail["orders"] == 0

    promo = {"code": "spring-10", "kind": "percent", "value": 10}
    created = await api.post("/api/v1/admin/promos", SUPER, promo)
    assert created.status_code == 201 and created.json()["code"] == "SPRING-10"
    assert (await api.post("/api/v1/admin/promos", SUPER, promo)).status_code == 409
    bad = await api.post("/api/v1/admin/promos", SUPER, {**promo, "code": "X", "value": 150})
    assert bad.status_code == 422
    updated = await api.client.put(
        f"/api/v1/admin/promos/{created.json()['id']}",
        headers=api.auth(SUPER),
        json={**promo, "is_active": False},
    )
    assert updated.json()["is_active"] is False

    banner = {"title": {"uz": "Aksiya"}, "gradient": "from-sky-500 to-violet-600"}
    b = (await api.post("/api/v1/admin/banners", SUPER, banner)).json()
    assert any(x["id"] == b["id"] for x in (await api.get("/api/v1/admin/banners", SUPER)).json())
    r = await api.client.delete(f"/api/v1/admin/banners/{b['id']}", headers=api.auth(SUPER))
    assert r.status_code == 204

    settings = (await api.get("/api/v1/admin/settings", SUPER)).json()
    assert settings["payment_mode"] == "manual" and settings["order_expiry_minutes"] == 30
    patched = (
        await api.patch("/api/v1/admin/settings", SUPER, {"order_expiry_minutes": 20})
    ).json()
    assert patched["order_expiry_minutes"] == 20
    assert (
        await api.patch("/api/v1/admin/settings", SUPER, {"payment_mode": "live"})
    ).status_code == 422
    assert (
        await api.patch("/api/v1/admin/settings", SUPER, {"order_expiry_minutes": "x"})
    ).status_code == 422

    emoji = (await api.get("/api/v1/admin/emoji", SUPER)).json()
    key = emoji[0]["key"]
    assert (
        await api.patch(f"/api/v1/admin/emoji/{key}", SUPER, {"custom_emoji_id": "abc"})
    ).status_code == 422
    ok = (await api.patch(f"/api/v1/admin/emoji/{key}", SUPER, {"custom_emoji_id": "123"})).json()
    assert ok["custom_emoji_id"] == "123"

    audit = (await api.get("/api/v1/admin/audit", SUPER)).json()
    actions = {a["action"] for a in audit["items"]}
    assert {"user.ban", "promo.save", "banner.delete", "emoji.update"} <= actions


async def test_reviews_tickets_and_broadcast(api: Api) -> None:
    await api.register(BUYER)
    order = await buy(api, BUYER)
    await api.post(
        "/api/v1/reviews", BUYER, {"order_id": order["id"], "rating": 4, "text": "Yaxshi"}
    )
    pending = (await api.get("/api/v1/admin/reviews", SUPER, params={"status": "pending"})).json()
    rid = pending["items"][0]["id"]
    approved = (
        await api.post(f"/api/v1/admin/reviews/{rid}/moderate", SUPER, {"approve": True})
    ).json()
    assert approved["status"] == "approved"

    await api.post("/api/v1/tickets/messages", BUYER, {"text": "Savol"})
    tickets = (await api.get("/api/v1/admin/tickets", SUPER, params={"status": "open"})).json()
    tid = tickets["items"][0]["id"]
    reply = (await api.post(f"/api/v1/admin/tickets/{tid}/reply", SUPER, {"text": "Javob"})).json()
    assert reply["delivered"] is True and reply["messages"][-1]["sender"] == "admin"
    closed = (await api.post(f"/api/v1/admin/tickets/{tid}/close", SUPER)).json()
    assert closed["status"] == "closed"

    size = (
        await api.get("/api/v1/admin/broadcasts/audience", SUPER, params={"audience": "buyers"})
    ).json()
    assert size["total"] == 1
    bad = await api.post(
        "/api/v1/admin/broadcasts",
        SUPER,
        {"text": "Hi", "buttons": [{"text": "Go", "url": "http://insecure"}]},
    )
    assert bad.status_code == 422
    created = (
        await api.post(
            "/api/v1/admin/broadcasts",
            SUPER,
            {
                "text": "<b>Yangi</b> aksiya!",
                "audience": "buyers",
                "buttons": [{"text": "Ochish", "url": "https://example.com"}],
            },
        )
    ).json()
    assert created["status"] == "scheduled" and created["total"] == 1

    session = RecordingSession()
    broadcaster = Broadcaster(Bot("42:TEST", session=session), api.services)
    broadcaster.delay = 0
    assert await broadcaster.run_once() is True
    assert await broadcaster.run_once() is False
    sent = [r for r in session.requests if isinstance(r, SendMessage)]
    assert [r.chat_id for r in sent] == [BUYER]
    listed = (await api.get("/api/v1/admin/broadcasts", SUPER)).json()
    assert listed[0]["status"] == "done" and listed[0]["sent"] == 1

    second = (await api.post("/api/v1/admin/broadcasts", SUPER, {"text": "Bekor"})).json()
    cancelled = (await api.post(f"/api/v1/admin/broadcasts/{second['id']}/cancel", SUPER)).json()
    assert cancelled["status"] == "cancelled"
    assert await broadcaster.run_once() is False


async def test_rejecting_a_receipt_needs_a_reason(api: Api) -> None:
    await api.register(BUYER)
    pid = (await api.get("/api/v1/products", BUYER)).json()["items"][0]["id"]
    order = (await api.post("/api/v1/orders", BUYER, {"product_id": pid})).json()
    await api.upload(order["id"], BUYER)
    assert (await api.get("/api/v1/admin/counters", SUPER)).json()["pending_review"] == 1
    empty = await api.post(f"/api/v1/admin/orders/{order['id']}/reject", SUPER, {"reason": ""})
    assert empty.status_code == 422
    api.session.requests.clear()
    r = await api.post(f"/api/v1/admin/orders/{order['id']}/reject", SUPER, {"reason": "Summa"})
    assert r.json()["handled"] and r.json()["order"]["status"] == "rejected"
    assert r.json()["order"]["reject_reason"] == "Summa"
    sent = [x for x in api.session.requests if isinstance(x, SendMessage)]
    assert any(int(x.chat_id) == BUYER and "Summa" in x.text for x in sent)
    mine = (await api.get(f"/api/v1/orders/{order['id']}", BUYER)).json()
    assert mine["reject_reason"] == "Summa" and mine["card"] is not None  # may pay again
    assert (await api.get("/api/v1/admin/counters", SUPER)).json()["pending_review"] == 0


async def test_cards_are_super_admin_only_and_masked(api: Api) -> None:
    await api.register(BUYER)
    r = await api.client.put(
        "/api/v1/admin/admins", headers=api.auth(SUPER), json={"user_id": BUYER, "role": "admin"}
    )
    assert r.status_code == 200
    assert (await api.get("/api/v1/admin/cards", BUYER)).status_code == 403
    body = {"number": "5614 6812 3456 7890", "holder_name": "VALI", "card_type": "uzcard"}
    assert (await api.post("/api/v1/admin/cards", BUYER, body)).status_code == 403

    created = await api.post("/api/v1/admin/cards", SUPER, {**body, "is_primary": True})
    assert created.status_code == 201
    card = created.json()
    assert card["masked"].endswith("7890") and "6812 3456" not in card["masked"]
    assert card["is_primary"]
    cards = (await api.get("/api/v1/admin/cards", SUPER)).json()
    assert sum(c["is_primary"] for c in cards) == 1  # the new primary replaced the old one
    full = (await api.get(f"/api/v1/admin/cards/{card['id']}/number", SUPER)).json()
    assert full["number"] == "5614681234567890"
    bad = await api.post("/api/v1/admin/cards", SUPER, {**body, "number": "1234 5678"})
    assert bad.status_code == 422
    updated = await api.client.put(
        f"/api/v1/admin/cards/{card['id']}",
        headers=api.auth(SUPER),
        json={**body, "is_active": False},
    )
    assert updated.json()["is_active"] is False
    deleted = await api.client.delete(f"/api/v1/admin/cards/{card['id']}", headers=api.auth(SUPER))
    assert deleted.status_code == 204


async def test_payment_settings_need_super_admin(api: Api) -> None:
    await api.register(BUYER)
    await api.client.put(
        "/api/v1/admin/admins", headers=api.auth(SUPER), json={"user_id": BUYER, "role": "admin"}
    )
    assert (
        await api.patch("/api/v1/admin/settings", BUYER, {"order_expiry_minutes": 45})
    ).status_code == 403
    assert (
        await api.patch("/api/v1/admin/settings", BUYER, {"brand_name": "Pro"})
    ).status_code == 200
    changed = (
        await api.patch(
            "/api/v1/admin/settings",
            SUPER,
            {
                "order_expiry_minutes": 45,
                "receipt_reminder_minutes": 5,
                "card_strategy": "round_robin",
                "payment_instructions": {"uz": "Aniq summani o'tkazing", "ru": "", "en": ""},
            },
        )
    ).json()
    assert changed["order_expiry_minutes"] == 45 and changed["card_strategy"] == "round_robin"
    assert (
        await api.patch("/api/v1/admin/settings", SUPER, {"order_expiry_minutes": 1})
    ).status_code == 422


async def test_bitrefill_key_management_and_linking(api: Api) -> None:
    import respx

    key = "personal-api-key-0000111122223333"
    await api.register(BUYER)
    await api.client.put(
        "/api/v1/admin/admins", headers=api.auth(SUPER), json={"user_id": BUYER, "role": "admin"}
    )
    status = (await api.get("/api/v1/admin/bitrefill", BUYER)).json()
    assert status["source"] == "none" and status["masked"] is None
    put = api.client.put
    assert (
        await put("/api/v1/admin/bitrefill/key", headers=api.auth(BUYER), json={"key": key})
    ).status_code == 403
    assert (await api.post("/api/v1/admin/bitrefill/test", BUYER)).status_code == 403

    with respx.mock(base_url=BITREFILL_URL, assert_all_called=False) as mock:
        balance = mock.get("/accounts/balance").respond(
            200, json={"data": {"balance": 12.5, "currency": "USD"}}
        )
        mock.get("/ping").respond(200, json={"data": {"message": "pong"}})
        search = mock.get("/products/search").respond(
            200,
            json={
                "data": [
                    {
                        "id": "steam-usa",
                        "name": "Steam",
                        "country_code": "US",
                        "currency": "USD",
                        "in_stock": True,
                        "packages": [{"id": "steam-usa<&>10", "value": "10", "price": 10.2}],
                    }
                ]
            },
        )
        saved = await put("/api/v1/admin/bitrefill/key", headers=api.auth(SUPER), json={"key": key})
        body = saved.json()
        assert body["source"] == "db" and body["masked"] == "••••3333"
        assert key not in saved.text
        assert body["balance"] == {"amount": "12.5", "currency": "USD", "low": True}
        assert balance.calls[-1].request.headers["authorization"] == f"Bearer {key}"

        test = (await api.post("/api/v1/admin/bitrefill/test", SUPER)).json()
        assert test["ok"] and test["balance"]["amount"] == "12.5"
        dash = (await api.get("/api/v1/admin/dashboard", SUPER)).json()
        assert dash["bitrefill_balance"]["currency"] == "USD"

        found = (
            await api.get("/api/v1/admin/bitrefill/products", BUYER, params={"q": "steam"})
        ).json()
        assert found[0]["packages"][0]["id"] == "steam-usa<&>10"
        assert search.calls[-1].request.url.params["q"] == "steam"

    pid = (await api.get("/api/v1/admin/products", SUPER)).json()[0]["id"]
    unlinked = await api.patch(
        f"/api/v1/admin/products/{pid}", SUPER, {"delivery_type": "bitrefill"}
    )
    assert unlinked.status_code == 422
    assert unlinked.json()["error"]["code"] == "bitrefill_not_linked"
    linked = (
        await api.patch(
            f"/api/v1/admin/products/{pid}",
            SUPER,
            {
                "delivery_type": "bitrefill",
                "bitrefill_product_id": "steam-usa",
                "bitrefill_package_id": "steam-usa<&>10",
                "bitrefill_name": "Steam 10 USD",
                "bitrefill_cost": "10.2",
                "bitrefill_currency": "USD",
            },
        )
    ).json()
    assert linked["delivery_type"] == "bitrefill" and linked["bitrefill_cost"] == "10.2"

    removed = (
        await api.client.delete("/api/v1/admin/bitrefill/key", headers=api.auth(SUPER))
    ).json()
    assert removed["source"] == "none"
    async with api.services.container.uow() as uow:
        from pro_service.db.models import AuditLog

        rows = (await uow.session.execute(select(AuditLog))).scalars().all()
    actions = [r.action for r in rows]
    assert "bitrefill.key_set" in actions and "bitrefill.key_removed" in actions
    assert all(key not in str(r.data) for r in rows)
