"""Referral program and contest leaderboard."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from pro_service.db.base import utcnow
from pro_service.db.models import Contest
from pro_service.db.uow import UnitOfWork, UowFactory
from pro_service.domain.enums import ReferralKind
from pro_service.services.settings import SettingsService


async def award_referral(
    uow: UnitOfWork,
    *,
    referrer_id: int,
    referee_id: int | None,
    kind: ReferralKind,
    points: int,
    order_id: int | None = None,
) -> bool:
    """Award points at most once per (referee, registration) or per order.

    Uniqueness is enforced by partial unique indexes, so concurrent or replayed
    events can't double-award. Returns ``True`` if points were added.
    """
    if points <= 0 or referrer_id == referee_id:
        return False
    contest = await uow.referral.active_contest(utcnow())
    created = await uow.referral.try_award(
        referrer_id=referrer_id,
        referee_id=referee_id,
        kind=kind,
        points=points,
        order_id=order_id,
        contest_id=contest.id if contest else None,
    )
    if created:
        referrer = await uow.users.get(referrer_id, for_update=True)
        if referrer is not None:
            referrer.points += points
    return created


@dataclass(frozen=True, slots=True)
class LeaderboardEntry:
    place: int
    user_id: int
    name: str
    points: int


@dataclass(frozen=True, slots=True)
class ContestView:
    contest: Contest | None
    leaderboard: list[LeaderboardEntry]
    my_points: int
    my_total_points: int
    my_place: int | None
    invited: int
    points_registration: int
    points_purchase: int


def mask_name(name: str) -> str:
    """Show leaderboard names without fully exposing them: ``Shamshodbek`` → ``Shams***``."""
    name = name.strip() or "—"
    keep = max(1, min(5, len(name) // 2))
    return name[:keep] + "***" if len(name) > keep else name


class ReferralService:
    def __init__(self, uow: UowFactory, runtime: SettingsService) -> None:
        self._uow = uow
        self._runtime = runtime

    async def view(self, user_id: int, *, limit: int = 10) -> ContestView:
        settings = await self._runtime.get()
        now = utcnow()
        async with self._uow() as uow:
            contest = await uow.referral.active_contest(now)
            since: datetime | None = contest.starts_at if contest else None
            until: datetime | None = contest.ends_at if contest else None
            rows = await uow.referral.leaderboard(since=since, until=until, limit=limit)
            my_points = await uow.referral.points_of(user_id, since=since, until=until)
            my_place = await uow.referral.rank_of(user_id, since=since, until=until)
            invited = await uow.referral.invited_count(user_id)
            user = await uow.users.get(user_id)
        board = [
            LeaderboardEntry(i, uid, mask_name(name), pts)
            for i, (uid, name, pts) in enumerate(rows, start=1)
        ]
        return ContestView(
            contest=contest,
            leaderboard=board,
            my_points=my_points,
            my_total_points=user.points if user else 0,
            my_place=my_place,
            invited=invited,
            points_registration=settings.referral_points_registration,
            points_purchase=settings.referral_points_purchase,
        )
