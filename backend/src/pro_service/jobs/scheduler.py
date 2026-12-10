"""A small asyncio scheduler for periodic jobs (ADR-0013).

Jobs run inside the bot process, next to the broadcaster: no extra process or library
(RAM is tight). Each run takes a Redis lock, so a second process (a deploy overlap, a
manual run) never runs the same job twice at once. A failing job is logged, reported to
super admins (rate-limited) and tried again at its next slot.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from redis.asyncio import Redis

from pro_service.core.logging import get_logger
from pro_service.db.base import utcnow

log = get_logger(__name__)

TASHKENT = ZoneInfo("Asia/Tashkent")
JobFn = Callable[[], Awaitable[object]]
ErrorHook = Callable[[BaseException, str], Awaitable[None]]


@dataclass(slots=True)
class Job:
    name: str
    fn: JobFn
    every: timedelta | None = None  # fixed interval …
    daily_at: time | None = None  # … or once a day at this Tashkent time
    lock_seconds: int = 300
    next_run: datetime = field(default_factory=utcnow)

    def schedule_next(self, now: datetime) -> None:
        if self.every is not None:
            self.next_run = now + self.every
            return
        assert self.daily_at is not None
        local = now.astimezone(TASHKENT)
        candidate = datetime.combine(local.date(), self.daily_at, tzinfo=TASHKENT)
        if candidate <= local:
            candidate += timedelta(days=1)
        self.next_run = candidate.astimezone(now.tzinfo)


class Scheduler:
    def __init__(
        self,
        redis: Redis,
        jobs: list[Job],
        *,
        on_error: ErrorHook | None = None,
        clock: Callable[[], datetime] = utcnow,
        tick_seconds: float = 5.0,
    ) -> None:
        self.redis = redis
        self.jobs = jobs
        self.on_error = on_error
        self.clock = clock
        self.tick_seconds = tick_seconds
        now = clock()
        for job in jobs:
            if job.daily_at is not None:
                job.schedule_next(now)  # daily jobs wait for their slot …
            else:
                job.next_run = now  # … interval jobs run now (by this scheduler's clock)

    async def run_job(self, job: Job) -> bool:
        """Run one job under its lock; ``False`` if another process holds it."""
        key = f"ps:job:{job.name}"
        if not await self.redis.set(key, "1", ex=job.lock_seconds, nx=True):
            return False
        started = self.clock()
        try:
            result = await job.fn()
            # Runs that did something are worth a line; idle runs only at debug level.
            emit = log.info if result else log.debug
            emit(
                "job.done",
                job=job.name,
                ms=round((self.clock() - started).total_seconds() * 1000),
                result=result if isinstance(result, int | str) else None,
            )
        except Exception as exc:
            log.exception("job.failed", job=job.name)
            if self.on_error is not None:
                await self.on_error(exc, f"job {job.name}")
        finally:
            await self.redis.delete(key)
        return True

    async def run_due(self) -> int:
        now = self.clock()
        ran = 0
        for job in self.jobs:
            if job.next_run <= now:
                job.schedule_next(now)
                ran += int(await self.run_job(job))
        return ran

    async def run_forever(self) -> None:
        log.info("scheduler.started", jobs=[j.name for j in self.jobs])
        while True:
            try:
                await self.run_due()
            except Exception:  # pragma: no cover - the loop itself must survive
                log.exception("scheduler.tick_failed")
            await asyncio.sleep(self.tick_seconds)
