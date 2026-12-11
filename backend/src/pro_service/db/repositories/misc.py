from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from pro_service.db.models import Admin, AuditLog, EmojiEntry, Setting
from pro_service.db.repositories.base import Repository


class AdminRepository(Repository[Admin]):
    model = Admin

    async def list(self) -> Sequence[Admin]:
        return (
            (await self.session.execute(select(Admin).order_by(Admin.created_at))).scalars().all()
        )


class SettingsRepository(Repository[Setting]):
    model = Setting

    async def all(self) -> dict[str, Any]:
        rows = (await self.session.execute(select(Setting))).scalars().all()
        return {row.key: row.value for row in rows}

    async def upsert(self, key: str, value: Any, *, updated_by: int | None = None) -> None:
        stmt = insert(Setting).values(key=key, value=value, updated_by=updated_by)
        stmt = stmt.on_conflict_do_update(
            index_elements=[Setting.key],
            set_={"value": stmt.excluded.value, "updated_by": updated_by},
        )
        await self.session.execute(stmt)

    async def remove(self, key: str) -> None:
        await self.session.execute(delete(Setting).where(Setting.key == key))


class EmojiRepository(Repository[EmojiEntry]):
    model = EmojiEntry

    async def all(self) -> Sequence[EmojiEntry]:
        return (
            (await self.session.execute(select(EmojiEntry).order_by(EmojiEntry.key)))
            .scalars()
            .all()
        )


class AuditRepository(Repository[AuditLog]):
    model = AuditLog

    def record(
        self,
        admin_id: int,
        action: str,
        entity: str,
        entity_id: str | int | None = None,
        data: dict[str, Any] | None = None,
    ) -> AuditLog:
        entry = AuditLog(
            admin_id=admin_id,
            action=action,
            entity=entity,
            entity_id=None if entity_id is None else str(entity_id),
            data=data or {},
        )
        self.session.add(entry)
        return entry
