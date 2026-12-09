from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from pro_service.db.base import Base


class Repository[ModelT: Base]:
    model: type[ModelT]

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, ident: Any, *, for_update: bool = False) -> ModelT | None:
        return await self.session.get(self.model, ident, with_for_update=for_update)

    def add(self, obj: ModelT) -> ModelT:
        self.session.add(obj)
        return obj

    async def delete(self, obj: ModelT) -> None:
        await self.session.delete(obj)
