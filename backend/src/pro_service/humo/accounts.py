"""The connected Telegram account: stored Fernet-encrypted, never logged or shown."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from pro_service.core.security import SecretBox
from pro_service.db.base import utcnow
from pro_service.db.models import HumoAccount
from pro_service.db.uow import UowFactory
from pro_service.humo.health import HealthBoard


@dataclass(frozen=True, slots=True)
class ListenerConfig:
    """What the listener needs to connect (secrets decrypted, in memory only)."""

    account_id: int
    api_id: int
    api_hash: str
    session: str
    tg_user_id: int | None

    def __repr__(self) -> str:  # never print secrets
        return f"ListenerConfig(account_id={self.account_id}, api_id=…, tg_user_id=…)"


@dataclass(frozen=True, slots=True)
class AccountInfo:
    connected: bool
    account_name: str = ""
    phone_masked: str = ""
    connected_at: datetime | None = None
    tg_user_id: int | None = None


def mask_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone)
    if len(digits) < 4:
        return "••••"
    return f"+{digits[:3]} ••• •• {digits[-2:]}" if len(digits) > 5 else f"•••{digits[-2:]}"


class AccountStore:
    def __init__(
        self,
        uow: UowFactory,
        box: SecretBox,
        board: HealthBoard,
        *,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._uow = uow
        self._box = box
        self._board = board
        self._clock = clock

    async def info(self) -> AccountInfo:
        async with self._uow() as uow:
            row = await uow.humo_accounts.current()
        if row is None or row.session_enc is None:
            return AccountInfo(False)
        return AccountInfo(
            True, row.account_name, row.phone_masked, row.connected_at, row.tg_user_id
        )

    async def config(self) -> ListenerConfig | None:
        async with self._uow() as uow:
            row = await uow.humo_accounts.current()
        if row is None or row.session_enc is None:
            return None
        return ListenerConfig(
            account_id=row.id,
            api_id=row.api_id,
            api_hash=self._box.decrypt(row.api_hash_enc),
            session=self._box.decrypt(row.session_enc),
            tg_user_id=row.tg_user_id,
        )

    async def save(
        self,
        *,
        api_id: int,
        api_hash: str,
        phone: str,
        session: str,
        tg_user_id: int | None,
        account_name: str,
        admin_id: int,
    ) -> None:
        async with self._uow() as uow:
            row = await uow.humo_accounts.current(for_update=True)
            if row is None:
                row = HumoAccount(api_id=api_id, api_hash_enc=b"", phone_masked="")
                uow.humo_accounts.add(row)
            row.api_id = api_id
            row.api_hash_enc = self._box.encrypt(api_hash)
            row.phone_masked = mask_phone(phone)
            row.session_enc = self._box.encrypt(session)
            row.tg_user_id = tg_user_id
            row.account_name = account_name[:128]
            row.connected_at = self._clock()
            row.connected_by = admin_id
            uow.audit.record(admin_id, "humo.connect", "humo", None, {"account": account_name[:64]})
            await uow.commit()
        await self._board.bump_config()

    async def wipe(self, *, admin_id: int) -> None:
        async with self._uow() as uow:
            row = await uow.humo_accounts.current(for_update=True)
            if row is not None:
                await uow.humo_accounts.delete(row)
            uow.audit.record(admin_id, "humo.disconnect", "humo", None, {})
            await uow.commit()
        await self._board.bump_config()
