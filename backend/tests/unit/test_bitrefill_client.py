"""Bitrefill client: parsing of documented shapes, error mapping and the retry policy."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import httpx
import pytest
import respx

from pro_service.bitrefill.client import (
    BitrefillClient,
    BitrefillError,
    Redemption,
    parse_product,
    parse_redemption,
)
from pro_service.bitrefill.keys import mask
from pro_service.core.exceptions import AppError
from pro_service.delivery.bitrefill.provider import format_redemption, poll_delay
from pro_service.services.receipt_files import ReceiptStore, sniff

BASE = "https://bitrefill.test/v2"


async def no_sleep(_: float) -> None:
    return None


def client(retries: int = 2) -> BitrefillClient:
    return BitrefillClient("k" * 20, base_url=BASE, retries=retries, sleep=no_sleep)


def test_packages_as_list_object_or_values_only() -> None:
    listed = parse_product(
        {"id": "steam", "packages": [{"package_id": "steam<&>10", "value": "10", "price": 9.8}]}
    )
    assert listed.packages[0].id == "steam<&>10" and listed.packages[0].price == Decimal("9.8")
    single = parse_product({"id": "g", "packages": {"id": "g-5", "value": 5}})
    assert [p.id for p in single.packages] == ["g-5"]
    values = parse_product({"id": "x", "packages": [{"value": 25}, "junk", {}]})
    assert [(p.id, p.value) for p in values.packages] == [("x<&>25", "25")]
    ranged = parse_product({"id": "r", "range": {"min": 5, "max": 100, "price_rate": "1.02"}})
    assert ranged.range is not None and ranged.range.step == Decimal(1)
    assert ranged.name == "r" and ranged.in_stock


def test_redemption_object_or_string() -> None:
    assert parse_redemption("Use code ABC").instructions == "Use code ABC"
    assert parse_redemption(None) == Redemption()
    full = parse_redemption(
        {
            "code": "C-1",
            "pin": "77",
            "link": "https://r.example/1",
            "extra_fields": [{"name": "Serial", "value": "S9"}, {"name": "empty", "value": ""}],
            "expiration_date": "2027-01-01",
        }
    )
    text = format_redemption([("Steam", full)])
    assert text.splitlines() == [
        "C-1",
        "PIN: 77",
        "https://r.example/1",
        "Serial: S9",
        "⏳ 2027-01-01",
    ]
    barcode = parse_redemption({"barcode_value": "123", "extra_fields": {"Card": "4"}})
    assert barcode.extra == {"Card": "4", "barcode": "123"}
    two = format_redemption([("A", Redemption(code="1")), ("B", Redemption(code="2"))])
    assert two == "A\n1\n\nB\n2"


def test_poll_delays_grow_and_stop() -> None:
    assert poll_delay(0).total_seconds() == 5
    assert poll_delay(100).total_seconds() == 120


def test_mask() -> None:
    assert mask("abcdefghijklmnop1234") == "••••1234"


@pytest.mark.parametrize(
    ("status", "body", "code"),
    [
        (400, {"error_code": "balance_too_low"}, "balance_too_low"),
        (403, {"message": "Not enough funds"}, "balance_too_low"),
        (400, {"error_code": "invalid_package_id"}, "unavailable_product"),
        (401, {"message": "Unauthorized", "status": "no_token"}, "unauthorized"),
        (403, {"message": "Forbidden"}, "forbidden"),
        (404, {"message": "missing"}, "not_found"),
        (400, {"error_code": "missing_param"}, "bad_request"),
    ],
)
async def test_error_mapping(status: int, body: dict[str, str], code: str) -> None:
    with respx.mock(base_url=BASE) as api:
        api.get("/accounts/balance").respond(status, json=body)
        with pytest.raises(BitrefillError) as err:
            async with client() as c:
                await c.balance()
    assert err.value.code == code


async def test_reads_retry_on_5xx_and_rate_limit() -> None:
    with respx.mock(base_url=BASE) as api:
        route = api.get("/accounts/balance")
        route.side_effect = [
            httpx.Response(503),
            httpx.Response(429, headers={"x-ratelimit-reset": "1"}),
            httpx.Response(200, json={"data": {"balance": "3.5", "currency": "USD"}}),
        ]
        async with client() as c:
            balance = await c.balance()
    assert balance.amount == Decimal("3.5") and route.call_count == 3


async def test_reads_give_up_as_api_down() -> None:
    with respx.mock(base_url=BASE) as api:
        api.get("/ping").mock(side_effect=httpx.ReadTimeout("slow"))
        with pytest.raises(BitrefillError, match="api_down"):
            async with client(retries=1) as c:
                await c.ping()


async def test_purchase_is_never_repeated_after_it_may_have_arrived() -> None:
    with respx.mock(base_url=BASE) as api:
        buy = api.post("/invoices")
        buy.side_effect = httpx.ReadTimeout("sent, no answer")
        with pytest.raises(BitrefillError, match="uncertain"):
            async with client() as c:
                await c.create_invoice("p", package_id="p<&>1")
        assert buy.call_count == 1

        buy.side_effect = None
        buy.respond(500, json={"message": "oops"})
        with pytest.raises(BitrefillError, match="uncertain"):
            async with client() as c:
                await c.create_invoice("p", value="12.5")
        assert buy.call_count == 2

        buy.respond(200, text="not json")
        with pytest.raises(BitrefillError, match="uncertain"):
            async with client() as c:
                await c.create_invoice("p", value="5")


async def test_purchase_retries_when_it_never_left() -> None:
    with respx.mock(base_url=BASE) as api:
        buy = api.post("/invoices")
        buy.side_effect = [
            httpx.ConnectError("refused"),
            httpx.Response(200, json={"data": {"id": "inv", "status": "unpaid", "orders": ["o1"]}}),
        ]
        async with client() as c:
            invoice = await c.create_invoice("p", value="7")
    assert invoice.id == "inv" and invoice.order_ids == ["o1"] and buy.call_count == 2


async def test_ids_stay_in_one_path_segment() -> None:
    with respx.mock(base_url=BASE) as api:
        route = api.get(url__regex=r"/products/.*").respond(200, json={"data": {"id": "a/b"}})
        async with client() as c:
            await c.product("a/../../accounts/balance")
        assert "%2F" in str(route.calls[0].request.url)
        with pytest.raises(BitrefillError):
            async with client() as c:
                await c.invoice("..")
        with pytest.raises(BitrefillError, match="unavailable_product"):
            async with client() as c:
                await c.create_invoice("p")


async def test_search_and_catalog_pages() -> None:
    with respx.mock(base_url=BASE) as api:
        search = api.get("/products/search").respond(200, json={"data": [{"id": "a"}, "x"]})
        listing = api.get("/products").respond(200, json={"data": [{"id": "b"}]})
        async with client() as c:
            assert [p.id for p in await c.search("q" * 200, limit=99)] == ["a"]
            assert [p.id for p in await c.products(country="UZ", limit=99)] == ["b"]
        params = search.calls[0].request.url.params
        assert len(params["q"]) == 100 and params["limit"] == "50"
        assert listing.calls[0].request.url.params["country"] == "UZ"


def test_receipt_types_are_sniffed() -> None:
    assert sniff(b"\x89PNG\r\n\x1a\n...") == "image/png"
    assert sniff(b"RIFF\0\0\0\0WEBPVP8 ") == "image/webp"
    assert sniff(b"%PDF-1.7") == "application/pdf"
    assert sniff(b"GIF89a") is None


async def test_receipt_store(tmp_path: Path) -> None:
    store = ReceiptStore(tmp_path, max_bytes=100)
    with pytest.raises(AppError, match="receipt_too_large"):
        store.check(b"%PDF-" + b"0" * 200)
    with pytest.raises(AppError, match="receipt_invalid"):
        store.check(b"hello")
    path, mime = await store.save(7, b"%PDF-1.4 tiny")
    assert path.startswith("receipts/7-") and path.endswith(".pdf") and mime == "application/pdf"
    assert (tmp_path / path.removeprefix("receipts/")).stat().st_mode & 0o777 == 0o600
    data, read_mime = await store.read(path)
    assert data == b"%PDF-1.4 tiny" and read_mime == "application/pdf"
    for bad in ("../etc/passwd", "receipts/../../etc/passwd", "other/x.pdf"):
        with pytest.raises(AppError):
            await store.read(bad)
