from __future__ import annotations

import os
from datetime import UTC, datetime, time, timedelta
from pathlib import Path

import fakeredis.aioredis
import pytest
from pydantic import SecretStr

from pro_service.core.config import Settings
from pro_service.jobs.backup import BackupError, pg_dump_command, rotate, run_backup
from pro_service.jobs.scheduler import Job, Scheduler

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)  # 17:00 in Tashkent


def test_daily_job_runs_at_tashkent_time() -> None:
    job = Job("backup", lambda: _noop(), daily_at=time(3, 30))
    job.schedule_next(NOW)
    assert job.next_run == datetime(2026, 12, 10, 22, 30, tzinfo=UTC)  # 03:30 +05
    job.schedule_next(job.next_run)
    assert job.next_run == datetime(2026, 12, 11, 22, 30, tzinfo=UTC)


async def _noop() -> None:
    return None


async def test_scheduler_runs_due_jobs_once_and_reports_errors() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    now = [NOW]
    calls: list[str] = []
    errors: list[str] = []

    async def ok() -> int:
        calls.append("ok")
        return 1

    async def boom() -> None:
        calls.append("boom")
        raise RuntimeError("broken")

    async def on_error(exc: BaseException, context: str) -> None:
        errors.append(f"{context}: {exc}")

    scheduler = Scheduler(
        redis,
        [Job("ok", ok, every=timedelta(minutes=1)), Job("boom", boom, every=timedelta(minutes=5))],
        on_error=on_error,
        clock=lambda: now[0],
    )
    assert await scheduler.run_due() == 2
    assert calls == ["ok", "boom"] and errors == ["job boom: broken"]
    assert await scheduler.run_due() == 0  # nothing due yet
    now[0] += timedelta(minutes=1)
    assert await scheduler.run_due() == 1
    assert calls[-1] == "ok"
    assert await redis.keys("ps:job:*") == []  # locks released


async def test_locked_job_is_skipped() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    ran: list[int] = []

    async def job() -> None:
        ran.append(1)

    scheduler = Scheduler(redis, [Job("x", job, every=timedelta(minutes=1))], clock=lambda: NOW)
    await redis.set("ps:job:x", "1")  # another process is running it
    assert await scheduler.run_due() == 0 and ran == []


def _settings(tmp_path: Path, url: str) -> Settings:
    return Settings(
        bot_token=SecretStr("1:x"),
        database_url=SecretStr(url),
        stock_encryption_key=SecretStr("k" * 44),
        backup_dir=tmp_path,
        backup_keep_days=3,
        _env_file=None,  # type: ignore[call-arg]
    )


def test_pg_dump_password_stays_out_of_the_command_line(tmp_path: Path) -> None:
    settings = _settings(tmp_path, "postgresql+asyncpg://shop:s3cret@db.local:5433/shopdb")
    args, env = pg_dump_command(settings, tmp_path / "x.dump")
    assert "s3cret" not in " ".join(args)
    assert env["PGPASSWORD"] == "s3cret"
    assert args[-1] == "shopdb"
    assert "--host=db.local" in args and "--port=5433" in args and "--username=shop" in args


def test_rotation_removes_old_files_but_keeps_the_newest(tmp_path: Path) -> None:
    def make(name: str, age_days: float) -> Path:
        path = tmp_path / name
        path.write_bytes(b"x")
        ts = (NOW - timedelta(days=age_days)).timestamp()
        os.utime(path, (ts, ts))
        return path

    old = make("pro-service-20261201-033000.dump", 9)
    recent = make("pro-service-20261209-033000.dump", 1)
    other = make("notes.txt", 30)
    assert rotate(tmp_path, 3, NOW) == [old]
    assert recent.exists() and other.exists() and not old.exists()

    only = tmp_path / "solo"
    only.mkdir()
    lone = make("solo/pro-service-20261101-033000.dump", 40)
    assert rotate(only, 3, NOW) == [] and lone.exists()  # the newest one always stays


async def test_failed_dump_leaves_no_partial_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path, "postgresql+asyncpg://u:p@127.0.0.1:1/nodb")
    monkeypatch.setenv("PATH", str(tmp_path))  # no pg_dump on PATH → cannot start
    fake = tmp_path / "pg_dump"
    fake.write_text("#!/bin/sh\necho 'connection refused' >&2\nexit 1\n")
    fake.chmod(0o755)
    with pytest.raises(BackupError, match="connection refused"):
        await run_backup(settings, now=NOW)
    assert _names(tmp_path) == ["pg_dump"]  # no .dump and no .partial left behind


def _names(directory: Path) -> list[str]:
    return sorted(p.name for p in directory.iterdir())
