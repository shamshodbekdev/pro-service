from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from pro_service.db.models import Contest, ReferralEvent, User
from pro_service.db.repositories.base import Repository
from pro_service.domain.enums import ContestStatus, ReferralKind


class ReferralRepository(Repository[ReferralEvent]):
    model = ReferralEvent

    async def try_award(
        self,
        *,
        referrer_id: int,
        referee_id: int | None,
        kind: ReferralKind,
        points: int,
        order_id: int | None = None,
        contest_id: int | None = None,
    ) -> bool:
        """Insert an award unless the partial unique index says it was already given."""
        index = {
            ReferralKind.REGISTERED: ("referee_id",),
            ReferralKind.PURCHASE: ("order_id",),
        }.get(kind)
        stmt = insert(ReferralEvent).values(
            referrer_id=referrer_id,
            referee_id=referee_id,
            kind=kind,
            points=points,
            order_id=order_id,
            contest_id=contest_id,
        )
        if index:
            stmt = stmt.on_conflict_do_nothing(
                index_elements=list(index), index_where=ReferralEvent.kind == kind.value
            )
        result = await self.session.execute(stmt.returning(ReferralEvent.id))
        return result.first() is not None

    async def invited_count(self, user_id: int) -> int:
        stmt = (
            select(func.count())
            .select_from(User)
            .where(User.referrer_id == user_id, User.registered_at.is_not(None))
        )
        return int((await self.session.execute(stmt)).scalar_one())

    async def leaderboard(
        self, *, since: datetime | None, until: datetime | None, limit: int = 10
    ) -> list[tuple[int, str, int]]:
        """Top users by points earned in the window: (user_id, display name, points)."""
        points = func.sum(ReferralEvent.points).label("points")
        stmt = select(ReferralEvent.referrer_id, points).group_by(ReferralEvent.referrer_id)
        if since is not None:
            stmt = stmt.where(ReferralEvent.created_at >= since)
        if until is not None:
            stmt = stmt.where(ReferralEvent.created_at < until)
        sub = stmt.subquery()
        query = (
            select(User.id, User.full_name, User.first_name, sub.c.points)
            .join(sub, sub.c.referrer_id == User.id)
            .where(sub.c.points > 0, User.is_banned.is_(False))
            .order_by(sub.c.points.desc(), User.id)
            .limit(limit)
        )
        rows = (await self.session.execute(query)).all()
        return [(uid, full or first or str(uid), int(p)) for uid, full, first, p in rows]

    async def points_of(
        self, user_id: int, *, since: datetime | None, until: datetime | None
    ) -> int:
        stmt = select(func.coalesce(func.sum(ReferralEvent.points), 0)).where(
            ReferralEvent.referrer_id == user_id
        )
        if since is not None:
            stmt = stmt.where(ReferralEvent.created_at >= since)
        if until is not None:
            stmt = stmt.where(ReferralEvent.created_at < until)
        return int((await self.session.execute(stmt)).scalar_one())

    async def rank_of(
        self, user_id: int, *, since: datetime | None, until: datetime | None
    ) -> int | None:
        mine = await self.points_of(user_id, since=since, until=until)
        if mine <= 0:
            return None
        totals = select(ReferralEvent.referrer_id, func.sum(ReferralEvent.points).label("p"))
        if since is not None:
            totals = totals.where(ReferralEvent.created_at >= since)
        if until is not None:
            totals = totals.where(ReferralEvent.created_at < until)
        sub = totals.group_by(ReferralEvent.referrer_id).subquery()
        ahead = select(func.count()).select_from(sub).where(sub.c.p > mine)
        return int((await self.session.execute(ahead)).scalar_one()) + 1

    async def active_contest(self, now: datetime) -> Contest | None:
        stmt = (
            select(Contest)
            .where(
                Contest.status == ContestStatus.ACTIVE,
                Contest.starts_at <= now,
                Contest.ends_at > now,
            )
            .order_by(Contest.starts_at.desc())
            .limit(1)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()
