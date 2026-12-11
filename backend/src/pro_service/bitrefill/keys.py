"""Where the Bitrefill API key comes from: the admin panel first, ``.env`` second.

The key saved in the admin panel is Fernet-encrypted in the ``settings`` table and
cached for a few seconds, so every running process (bot, API) picks up a new key
without a restart. It is never logged and never returned whole: callers get the last
four characters for display.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pro_service.bitrefill.client import BitrefillClient
from pro_service.core.config import Settings
from pro_service.core.exceptions import ValidationError
from pro_service.core.security import SecretBox
from pro_service.db.base import utcnow
from pro_service.db.uow import UowFactory

SETTING_KEY = "secret.bitrefill_api_key"
ClientFactory = Callable[[str], BitrefillClient]


@dataclass(frozen=True, slots=True)
class KeyInfo:
    source: str  # "db" | "env" | "none"
    masked: str | None
    updated_at: str | None = None
    updated_by: int | None = None

    @property
    def configured(self) -> bool:
        return self.source != "none"


def mask(key: str) -> str:
    return f"••••{key[-4:]}" if len(key) >= 8 else "••••"


class BitrefillKeys:
    def __init__(
        self,
        uow: UowFactory,
        box: SecretBox,
        settings: Settings,
        *,
        ttl: float = 5.0,
        client_factory: ClientFactory | None = None,
    ) -> None:
        self._uow = uow
        self._box = box
        self._settings = settings
        self._ttl = ttl
        self._cached: tuple[str | None, dict[str, Any] | None] | None = None
        self._loaded_at = 0.0
        self._factory = client_factory or (
            lambda key: BitrefillClient(key, base_url=settings.bitrefill_base_url)
        )

    async def _stored(self) -> tuple[str | None, dict[str, Any] | None]:
        if self._cached is not None and time.monotonic() - self._loaded_at < self._ttl:
            return self._cached
        async with self._uow() as uow:
            raw = (await uow.settings.all()).get(SETTING_KEY)
        key = None
        if isinstance(raw, dict) and raw.get("enc"):
            key = self._box.decrypt(str(raw["enc"]).encode())
        self._cached = (key, raw if isinstance(raw, dict) else None)
        self._loaded_at = time.monotonic()
        return self._cached

    async def current(self) -> str | None:
        key, _ = await self._stored()
        if key:
            return key
        env = self._settings.bitrefill_api_key
        return env.get_secret_value() if env and env.get_secret_value() else None

    async def info(self) -> KeyInfo:
        key, raw = await self._stored()
        if key:
            return KeyInfo(
                "db",
                mask(key),
                (raw or {}).get("updated_at"),
                (raw or {}).get("updated_by"),
            )
        env = self._settings.bitrefill_api_key
        if env and env.get_secret_value():
            return KeyInfo("env", mask(env.get_secret_value()))
        return KeyInfo("none", None)

    async def client(self) -> BitrefillClient | None:
        key = await self.current()
        return self._factory(key) if key else None

    def client_for(self, key: str) -> BitrefillClient:
        return self._factory(key)

    async def save(self, key: str, *, admin_id: int) -> KeyInfo:
        key = key.strip()
        if len(key) < 16 or any(c.isspace() for c in key):
            raise ValidationError("bitrefill_key_invalid")
        value = {
            "enc": self._box.encrypt(key).decode(),
            "updated_at": utcnow().isoformat(timespec="seconds"),
            "updated_by": admin_id,
        }
        async with self._uow() as uow:
            await uow.settings.upsert(SETTING_KEY, value, updated_by=admin_id)
            # The audit row never contains the key, only that it changed.
            uow.audit.record(admin_id, "bitrefill.key_set", "settings", None, {"key": mask(key)})
            await uow.commit()
        self.invalidate()
        return await self.info()

    async def remove(self, *, admin_id: int) -> KeyInfo:
        async with self._uow() as uow:
            await uow.settings.remove(SETTING_KEY)
            uow.audit.record(admin_id, "bitrefill.key_removed", "settings", None, {})
            await uow.commit()
        self.invalidate()
        return await self.info()

    def invalidate(self) -> None:
        self._cached = None
