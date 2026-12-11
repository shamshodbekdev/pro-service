"""Bitrefill API v2 client (Personal API key, ``Authorization: Bearer``).

Only endpoints and fields described in the public docs are used; see
``docs/integrations/bitrefill.md``. Where the docs disagree with themselves (the shape
of ``packages``, of ``redemption_info``, of the ping answer) the parser accepts both
documented forms.

Retries: GET requests are retried with backoff on network errors, 5xx and 429.
``POST /invoices`` spends money and the API documents no idempotency key, so it is
retried only when the request certainly did not reach Bitrefill (connection refused /
connect timeout) or was rate-limited. Any other failure after sending it is reported as
``uncertain``: the caller must not buy again until someone has checked.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import quote

import httpx

from pro_service.core.logging import get_logger

log = get_logger(__name__)

DEFAULT_BASE_URL = "https://api.bitrefill.com/v2"

# Invoice states after which nothing changes any more (webhooks/integration-flow docs).
FINAL_INVOICE_STATES = frozenset({"complete", "denied", "payment_error", "blocked"})
FAILED_INVOICE_STATES = frozenset({"denied", "payment_error", "blocked"})
DELIVERED_ORDER_STATES = frozenset({"delivered"})
FAILED_ORDER_STATES = frozenset({"failed", "refunded"})


class BitrefillError(Exception):
    """A failed call. ``code`` is stable and maps to an admin-facing reason.

    * ``unauthorized`` / ``forbidden``: the key is wrong, revoked or lacks access
    * ``balance_too_low``: not enough balance for the purchase
    * ``unavailable_product``: not found, out of stock, invalid package or value
    * ``rate_limited``: too many requests (after retries)
    * ``api_down``: network error or 5xx (after retries)
    * ``uncertain``: a purchase request may have been processed; do not repeat it
    * ``bad_request``: anything else the API refused
    """

    def __init__(
        self, code: str, message: str = "", *, status: int | None = None, api_code: str = ""
    ) -> None:
        self.code = code
        self.message = message
        self.status = status
        self.api_code = api_code
        super().__init__(f"{code}: {message}" if message else code)


@dataclass(frozen=True, slots=True)
class Package:
    id: str
    value: str
    price: Decimal | None  # in the account currency


@dataclass(frozen=True, slots=True)
class Range:
    min: Decimal
    max: Decimal
    step: Decimal
    price_rate: Decimal | None


@dataclass(frozen=True, slots=True)
class ProductInfo:
    id: str
    name: str
    country_code: str
    country_name: str
    currency: str
    image: str | None
    in_stock: bool
    packages: list[Package] = field(default_factory=list)
    range: Range | None = None

    def package(self, package_id: str) -> Package | None:
        return next((p for p in self.packages if p.id == package_id), None)


@dataclass(frozen=True, slots=True)
class Balance:
    amount: Decimal
    currency: str


@dataclass(frozen=True, slots=True)
class InvoiceInfo:
    id: str
    status: str
    order_ids: list[str]
    order_states: dict[str, str]
    raw: dict[str, Any]

    @property
    def is_final(self) -> bool:
        return self.status in FINAL_INVOICE_STATES


@dataclass(frozen=True, slots=True)
class Redemption:
    code: str | None = None
    pin: str | None = None
    link: str | None = None
    instructions: str | None = None
    expiration_date: str | None = None
    extra: dict[str, str] = field(default_factory=dict)

    @property
    def is_empty(self) -> bool:
        return not (self.code or self.pin or self.link or self.instructions or self.extra)


@dataclass(frozen=True, slots=True)
class OrderInfo:
    id: str
    status: str
    product_name: str
    redemption: Redemption
    raw: dict[str, Any]


Sleep = Callable[[float], Awaitable[None]]


def _dec(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def parse_product(data: dict[str, Any]) -> ProductInfo:
    raw_packages = data.get("packages") or []
    if isinstance(raw_packages, dict):  # the OpenAPI schema shows a single object
        raw_packages = [raw_packages]
    packages: list[Package] = []
    for item in raw_packages:
        if not isinstance(item, dict):
            continue
        pid = _str(item.get("package_id") or item.get("id"))
        value = _str(item.get("value"))
        if pid is None and value is not None:
            pid = f"{data.get('id')}<&>{value}"
        if pid is None:
            continue
        packages.append(Package(pid, value or pid.split("<&>")[-1], _dec(item.get("price"))))
    rng = None
    raw_range = data.get("range")
    if isinstance(raw_range, dict) and raw_range.get("min") is not None:
        low, high = _dec(raw_range.get("min")), _dec(raw_range.get("max"))
        if low is not None and high is not None:
            rng = Range(
                low,
                high,
                _dec(raw_range.get("step")) or Decimal(1),
                _dec(raw_range.get("price_rate")),
            )
    return ProductInfo(
        id=str(data.get("id", "")),
        name=str(data.get("name") or data.get("id") or ""),
        country_code=str(data.get("country_code") or ""),
        country_name=str(data.get("country_name") or ""),
        currency=str(data.get("currency") or ""),
        image=_str(data.get("image")),
        in_stock=bool(data.get("in_stock", True)),
        packages=packages,
        range=rng,
    )


def parse_invoice(data: dict[str, Any]) -> InvoiceInfo:
    order_ids: list[str] = []
    states: dict[str, str] = {}
    for item in data.get("orders") or []:
        if isinstance(item, dict):
            oid = _str(item.get("id") or item.get("order_id"))
            if oid:
                order_ids.append(oid)
                if item.get("status"):
                    states[oid] = str(item["status"])
        elif _str(item):
            order_ids.append(str(item))
    return InvoiceInfo(
        id=str(data.get("id", "")),
        status=str(data.get("status") or ""),
        order_ids=order_ids,
        order_states=states,
        raw=data,
    )


def parse_redemption(value: Any) -> Redemption:
    """``redemption_info`` is an object in the guides and a string in the schema."""
    if isinstance(value, str):
        return Redemption(instructions=_str(value))
    if not isinstance(value, dict):
        return Redemption()
    extra: dict[str, str] = {}
    raw_extra = value.get("extra_fields")
    if isinstance(raw_extra, dict):
        extra = {str(k): str(v) for k, v in raw_extra.items() if v not in (None, "")}
    elif isinstance(raw_extra, list):
        for item in raw_extra:
            if isinstance(item, dict) and item.get("value") not in (None, ""):
                extra[str(item.get("name") or item.get("label") or "info")] = str(item["value"])
    if value.get("barcode_value") and not value.get("code"):
        extra.setdefault("barcode", str(value["barcode_value"]))
    return Redemption(
        code=_str(value.get("code")),
        pin=_str(value.get("pin")),
        link=_str(value.get("link")),
        instructions=_str(value.get("instructions")),
        expiration_date=_str(value.get("expiration_date")),
        extra=extra,
    )


def parse_order(data: dict[str, Any]) -> OrderInfo:
    product = data.get("product") if isinstance(data.get("product"), dict) else {}
    return OrderInfo(
        id=str(data.get("id", "")),
        status=str(data.get("status") or ""),
        product_name=str((product or {}).get("name") or ""),
        redemption=parse_redemption(data.get("redemption_info")),
        raw=data,
    )


def _error_from(response: httpx.Response) -> BitrefillError:
    try:
        body = response.json()
    except ValueError:
        body = {}
    if not isinstance(body, dict):
        body = {}
    api_code = str(body.get("error_code") or body.get("status") or "")
    message = str(body.get("message") or body.get("error") or response.reason_phrase or "")[:300]
    status = response.status_code
    lowered = f"{api_code} {message}".lower()
    if api_code == "balance_too_low" or "funds" in lowered or "insufficient balance" in lowered:
        code = "balance_too_low"
    elif (
        api_code
        in {
            "not_found",
            "out_of_stock",
            "invalid_package_id",
            "invalid_value",
            "invalid_quantity",
            "unsupported_operator",
        }
        or "out of stock" in lowered
    ):
        code = "unavailable_product"
    elif status == 401:
        code = "unauthorized"
    elif status == 403:
        code = "forbidden"
    elif status == 404:
        code = "not_found"
    elif status == 429:
        code = "rate_limited"
    elif status >= 500:
        code = "api_down"
    else:
        code = "bad_request"
    return BitrefillError(code, message, status=status, api_code=api_code)


def _seg(value: str) -> str:
    """One URL path segment: ids never reach another endpoint (``../``, ``?``)."""
    if not value or value in (".", ".."):
        raise BitrefillError("bad_request", "empty id")
    return quote(value, safe="")


class BitrefillClient:
    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 20.0,
        retries: int = 3,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
            timeout=httpx.Timeout(timeout, connect=10.0),
            transport=transport,
        )
        self._retries = retries
        self._sleep = sleep

    async def __aenter__(self) -> BitrefillClient:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._client.aclose()

    # ------------------------------------------------------------------ transport

    async def _wait(self, attempt: int, response: httpx.Response | None = None) -> None:
        delay = min(0.5 * 2**attempt, 8.0)
        if response is not None and response.status_code == 429:
            reset = response.headers.get("x-ratelimit-reset")
            if reset and reset.isdigit():
                delay = min(max(int(reset) - time.time(), 1.0), 30.0)
        await self._sleep(delay)

    async def _request(
        self, method: str, path: str, *, json: Any = None, params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        spends_money = method == "POST" and path == "/invoices"
        attempt = 0
        while True:
            try:
                response = await self._client.request(method, path, json=json, params=params)
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                # The request never reached Bitrefill: safe to repeat, even a purchase.
                if attempt < self._retries:
                    await self._wait(attempt)
                    attempt += 1
                    continue
                raise BitrefillError("api_down", type(exc).__name__) from exc
            except httpx.TransportError as exc:
                if spends_money:
                    raise BitrefillError("uncertain", type(exc).__name__) from exc
                if attempt < self._retries:
                    await self._wait(attempt)
                    attempt += 1
                    continue
                raise BitrefillError("api_down", type(exc).__name__) from exc

            if response.status_code < 400:
                try:
                    body = response.json()
                except ValueError as exc:
                    if spends_money:
                        raise BitrefillError("uncertain", "unreadable answer") from exc
                    raise BitrefillError("api_down", "unreadable answer") from exc
                return body if isinstance(body, dict) else {"data": body}

            error = _error_from(response)
            retryable = response.status_code == 429 or (
                response.status_code >= 500 and not spends_money
            )
            if retryable and attempt < self._retries:
                await self._wait(attempt, response)
                attempt += 1
                continue
            if spends_money and response.status_code >= 500:
                raise BitrefillError(
                    "uncertain", error.message, status=error.status, api_code=error.api_code
                )
            raise error

    @staticmethod
    def _data(body: dict[str, Any]) -> Any:
        return body.get("data", body)

    # ------------------------------------------------------------------ endpoints

    async def ping(self) -> bool:
        body = await self._request("GET", "/ping")
        data = body.get("data")
        message = body.get("message") or (data.get("message") if isinstance(data, dict) else "")
        return str(message).lower() == "pong"

    async def balance(self) -> Balance:
        data = self._data(await self._request("GET", "/accounts/balance"))
        amount = _dec(data.get("balance")) if isinstance(data, dict) else None
        if amount is None:
            raise BitrefillError("bad_request", "balance missing in the answer")
        return Balance(amount, str(data.get("currency") or ""))

    async def search(self, query: str, *, limit: int = 25) -> list[ProductInfo]:
        body = await self._request(
            "GET", "/products/search", params={"q": query[:100], "limit": min(limit, 50)}
        )
        return [parse_product(p) for p in self._data(body) or [] if isinstance(p, dict)]

    async def products(
        self, *, country: str | None = None, start: int = 0, limit: int = 50
    ) -> list[ProductInfo]:
        params: dict[str, Any] = {"start": start, "limit": min(limit, 50)}
        if country:
            params["country"] = country
        body = await self._request("GET", "/products", params=params)
        return [parse_product(p) for p in self._data(body) or [] if isinstance(p, dict)]

    async def product(self, product_id: str) -> ProductInfo:
        body = await self._request("GET", f"/products/{_seg(product_id)}")
        return parse_product(self._data(body))

    async def create_invoice(
        self, product_id: str, *, package_id: str | None = None, value: str | None = None
    ) -> InvoiceInfo:
        """Buy one item, paid at once from the account balance (``auto_pay``)."""
        item: dict[str, Any] = {"product_id": product_id, "quantity": 1}
        if package_id:
            item["package_id"] = package_id
        elif value:
            item["value"] = float(Decimal(value)) if "." in value else int(Decimal(value))
        else:
            raise BitrefillError("unavailable_product", "no package or value linked")
        body = await self._request(
            "POST",
            "/invoices",
            json={"products": [item], "payment_method": "balance", "auto_pay": True},
        )
        return parse_invoice(self._data(body))

    async def invoice(self, invoice_id: str) -> InvoiceInfo:
        body = await self._request("GET", f"/invoices/{_seg(invoice_id)}")
        return parse_invoice(self._data(body))

    async def order(self, order_id: str) -> OrderInfo:
        return parse_order(self._data(await self._request("GET", f"/orders/{_seg(order_id)}")))
