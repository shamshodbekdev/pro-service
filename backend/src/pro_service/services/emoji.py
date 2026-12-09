from __future__ import annotations

import time

from pro_service.core.emoji import EmojiRegistry
from pro_service.db.uow import UowFactory
from pro_service.services.settings import SettingsService


class EmojiService:
    """Builds the effective :class:`EmojiRegistry` (defaults + admin overrides), cached."""

    def __init__(self, uow: UowFactory, runtime: SettingsService, *, ttl: float = 30.0) -> None:
        self._uow = uow
        self._runtime = runtime
        self._ttl = ttl
        self._cached: EmojiRegistry | None = None
        self._at = 0.0

    async def registry(self) -> EmojiRegistry:
        settings = await self._runtime.get()
        if (
            self._cached is not None
            and time.monotonic() - self._at < self._ttl
            and self._cached.custom_enabled == settings.custom_emoji_enabled
        ):
            return self._cached
        async with self._uow() as uow:
            rows = await uow.emoji.all()
        overrides = {r.key: (r.custom_emoji_id, r.fallback) for r in rows}
        self._cached = EmojiRegistry(overrides, custom_enabled=settings.custom_emoji_enabled)
        self._at = time.monotonic()
        return self._cached

    def invalidate(self) -> None:
        self._cached = None
