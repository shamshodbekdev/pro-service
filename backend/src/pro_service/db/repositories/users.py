from __future__ import annotations

from datetime import datetime

from sqlalchemy import ColumnElement, func, or_, select, update

from pro_service.db.models import User
from pro_service.db.repositories.base import Repository


class UserRepository(Repository[User]):
    model = User

    async def mark_bot_blocked(self, user_id: int, blocked: bool = True) -> None:
        await self.session.execute(
            update(User).where(User.id == user_id).values(bot_blocked=blocked)
        )

    async def touch(self, user_id: int, when: datetime) -> None:
        await self.session.execute(
            update(User).where(User.id == user_id).values(last_seen_at=when, bot_blocked=False)
        )

    async def count_registered_since(self, since: datetime) -> int:
        stmt = select(func.count()).select_from(User).where(User.registered_at >= since)
        return int((await self.session.execute(stmt)).scalar_one())

    async def search(self, query: str | None, *, limit: int, offset: int) -> tuple[list[User], int]:
        stmt = select(User)
        if query:
            q = query.strip().lstrip("@")
            conds: list[ColumnElement[bool]] = [
                User.username.ilike(f"%{q}%"),
                User.full_name.ilike(f"%{q}%"),
                User.first_name.ilike(f"%{q}%"),
                User.phone.ilike(f"%{q}%"),
            ]
            if q.isdigit():
                conds.append(User.id == int(q))
            stmt = stmt.where(or_(*conds))
        total = (
            await self.session.execute(select(func.count()).select_from(stmt.subquery()))
        ).scalar_one()
        rows = await self.session.execute(
            stmt.order_by(User.created_at.desc()).limit(limit).offset(offset)
        )
        return list(rows.scalars()), int(total)
