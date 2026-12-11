"""Bitrefill in the back office: key status, connection test, balance, catalog search.

All calls here are read-only. The balance is cached in Redis for five minutes because
``GET /accounts/balance`` allows only 60 calls per 10 minutes for the whole account.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal

from redis.asyncio import Redis

from pro_service.bitrefill.client import Balance, BitrefillClient, BitrefillError, ProductInfo
from pro_service.bitrefill.keys import BitrefillKeys, KeyInfo
from pro_service.core.exceptions import ConflictError
from pro_service.core.logging import get_logger
from pro_service.services.settings import SettingsService

log = get_logger(__name__)

BALANCE_CACHE = "ps:bitrefill:balance"
BALANCE_TTL = 300


@dataclass(frozen=True, slots=True)
class ConnectionTest:
    ok: bool
    balance: Balance | None = None
    error: str | None = None


class BitrefillService:
    def __init__(self, keys: BitrefillKeys, redis: Redis, runtime: SettingsService) -> None:
        self.keys = keys
        self._redis = redis
        self._runtime = runtime

    async def info(self) -> KeyInfo:
        return await self.keys.info()

    async def test(self, key: str | None = None) -> ConnectionTest:
        """Ping and read the balance with the stored key (or a key about to be saved)."""
        client = self.keys.client_for(key) if key else await self.keys.client()
        if client is None:
            return ConnectionTest(False, error="no_api_key")
        try:
            async with client:
                if not await client.ping():
                    return ConnectionTest(False, error="bad_request")
                balance = await client.balance()
        except BitrefillError as exc:
            return ConnectionTest(False, error=exc.code)
        await self._cache(balance)
        return ConnectionTest(True, balance)

    async def balance(self, *, fresh: bool = False) -> Balance | None:
        if not fresh:
            cached = await self._redis.get(BALANCE_CACHE)
            if cached:
                data = json.loads(cached)
                return Balance(Decimal(data["amount"]), data["currency"])
        client = await self.keys.client()
        if client is None:
            return None
        try:
            async with client:
                balance = await client.balance()
        except BitrefillError as exc:
            log.warning("bitrefill.balance_failed", code=exc.code)
            return None
        await self._cache(balance)
        return balance

    async def _cache(self, balance: Balance) -> None:
        payload = json.dumps({"amount": str(balance.amount), "currency": balance.currency})
        await self._redis.set(BALANCE_CACHE, payload, ex=BALANCE_TTL)

    async def forget_balance(self) -> None:
        await self._redis.delete(BALANCE_CACHE)

    async def low_balance(self) -> Balance | None:
        """The balance if it is below the admin's threshold (``None`` when fine or unknown)."""
        settings = await self._runtime.get()
        balance = await self.balance()
        if balance is None or settings.bitrefill_low_balance <= 0:
            return None
        return balance if balance.amount < Decimal(str(settings.bitrefill_low_balance)) else None

    async def search(self, query: str, *, country: str | None = None) -> list[ProductInfo]:
        client = await self._client()
        try:
            async with client:
                items = await client.search(query, limit=50)
        except BitrefillError as exc:
            raise ConflictError(f"bitrefill_{exc.code}") from exc
        if country:
            code = country.strip().upper()
            items = [p for p in items if p.country_code.upper() in (code, "XI", "")]
        return items

    async def product(self, product_id: str) -> ProductInfo:
        client = await self._client()
        try:
            async with client:
                return await client.product(product_id)
        except BitrefillError as exc:
            raise ConflictError(f"bitrefill_{exc.code}") from exc

    async def _client(self) -> BitrefillClient:
        client = await self.keys.client()
        if client is None:
            raise ConflictError("bitrefill_no_api_key")
        return client
