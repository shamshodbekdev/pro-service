"""Daily database backup with ``pg_dump`` and rotation."""

from __future__ import annotations

import asyncio
import os
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy.engine import make_url

from pro_service.core.config import Settings
from pro_service.core.logging import get_logger
from pro_service.db.base import utcnow

log = get_logger(__name__)
PREFIX = "pro-service-"
SUFFIX = ".dump"


class BackupError(RuntimeError):
    pass


def pg_dump_command(settings: Settings, target: Path) -> tuple[list[str], dict[str, str]]:
    """Command line and environment for ``pg_dump``; the password goes in the environment
    (never on the command line, where other users could see it)."""
    url = make_url(settings.database_url.get_secret_value())
    args = [
        "pg_dump",
        "--format=custom",
        "--no-owner",
        "--no-privileges",
        f"--file={target}",
        f"--host={url.host or '127.0.0.1'}",
        f"--port={url.port or 5432}",
        f"--username={url.username or ''}",
        url.database or "",
    ]
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "PGCONNECT_TIMEOUT": "10"}
    if url.password:
        env["PGPASSWORD"] = str(url.password)
    return args, env


def rotate(directory: Path, keep_days: int, now: datetime) -> list[Path]:
    """Delete backups older than ``keep_days`` (the newest one is always kept)."""
    files = sorted(directory.glob(f"{PREFIX}*{SUFFIX}"))
    cutoff = (now - timedelta(days=keep_days)).timestamp()
    removed = [f for f in files[:-1] if f.stat().st_mtime < cutoff]
    for f in removed:
        f.unlink(missing_ok=True)
    return removed


async def run_backup(settings: Settings, *, now: datetime | None = None) -> Path:
    now = now or utcnow()
    directory = settings.backup_dir
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = directory / f"{PREFIX}{now:%Y%m%d-%H%M%S}{SUFFIX}"
    partial = target.with_suffix(".partial")
    args, env = pg_dump_command(settings, partial)
    proc = await asyncio.create_subprocess_exec(
        *args, env=env, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE
    )
    _, stderr = await proc.communicate()
    if proc.returncode != 0:
        partial.unlink(missing_ok=True)
        raise BackupError(stderr.decode(errors="replace").strip()[:500] or "pg_dump failed")
    partial.chmod(0o600)
    partial.rename(target)
    removed = rotate(directory, settings.backup_keep_days, now)
    log.info("backup.done", file=target.name, bytes=target.stat().st_size, removed=len(removed))
    return target
