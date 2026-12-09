"""Mandatory channel subscription check."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence

from redis.asyncio import Redis

from pro_service.db.models import RequiredChannel
from pro_service.db.uow import UowFactory
from pro_service.services.settings import SettingsService

MembershipCheck = Callable[[int, int], Awaitable[bool]]  # (chat_id, user_id) -> is member


class ChannelGate:
    """Returns the channels a user still has to join. Positive results are cached briefly."""

    def __init__(
        self, uow: UowFactory, runtime: SettingsService, redis: Redis, *, ttl: int = 120
    ) -> None:
        self._uow = uow
        self._runtime = runtime
        self._redis = redis
        self._ttl = ttl

    async def channels(self) -> Sequence[RequiredChannel]:
        async with self._uow() as uow:
            return await uow.channels.list()

    async def missing(
        self, user_id: int, check: MembershipCheck, *, use_cache: bool = True
    ) -> list[RequiredChannel]:
        settings = await self._runtime.get()
        if not settings.channel_check_enabled:
            return []
        cache_key = f"ps:chan:ok:{user_id}"
        if use_cache and await self._redis.get(cache_key):
            return []
        missing = [c for c in await self.channels() if not await check(c.chat_id, user_id)]
        if not missing:
            await self._redis.set(cache_key, "1", ex=self._ttl)
        return missing
