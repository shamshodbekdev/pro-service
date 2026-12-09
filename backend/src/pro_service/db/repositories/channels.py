from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import select

from pro_service.db.models import Banner, RequiredChannel
from pro_service.db.repositories.base import Repository


class ChannelRepository(Repository[RequiredChannel]):
    model = RequiredChannel

    async def list(self, *, active_only: bool = True) -> Sequence[RequiredChannel]:
        stmt = select(RequiredChannel).order_by(RequiredChannel.position, RequiredChannel.id)
        if active_only:
            stmt = stmt.where(RequiredChannel.is_active.is_(True))
        return (await self.session.execute(stmt)).scalars().all()


class BannerRepository(Repository[Banner]):
    model = Banner

    async def list(self, *, active_only: bool = True) -> Sequence[Banner]:
        stmt = select(Banner).order_by(Banner.position, Banner.id)
        if active_only:
            stmt = stmt.where(Banner.is_active.is_(True))
        return (await self.session.execute(stmt)).scalars().all()
