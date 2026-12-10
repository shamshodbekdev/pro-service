# 0013. Scheduled jobs: a small scheduler inside the bot process

- Status: Accepted
- Date: 2026-12-10

## Context
Stage 1 needs a few periodic jobs:

* expire unpaid orders after 15 minutes and release their stock;
* remind users 3 days and 1 day before a subscription ends, with one-tap renewal;
* mark ended subscriptions as expired;
* back up the database every day, with rotation.

The spec suggested APScheduler or arq in a separate worker. The server has little RAM,
and every job either sends Telegram messages or is tiny.

## Decision
* A ~100-line asyncio `Scheduler` (`pro_service.jobs.scheduler`) runs inside the bot
  process, next to the broadcaster. It needs no new dependency and no fourth service, and
  the bot already owns the Telegram connection and its rate limits.
* Jobs run either at a fixed interval (orders every minute, subscriptions every 5 and 15
  minutes) or daily at a Tashkent time (backup at 03:30).
* Every run holds a Redis lock (`ps:job:<name>`). Two processes, such as during a deploy
  overlap, never run the same job at once.
* Jobs are idempotent and at-most-once towards users. Reminder flags are set in the same
  transaction that selects the subscriptions, before anything is sent. Order and
  subscription expiry change state under row locks.
* A failing job is logged and reported to super admins (rate-limited), then retried at its
  next slot. It never stops the bot.
* The order-expiry message follows ADR-0011: the order message keeps its text, and its pay
  buttons become one «Choose again» button. Reminders and "subscription ended" are new
  messages with «Renew now».
* Backups use `pg_dump --format=custom` into `BACKUP_DIR`, as files with mode 0600. The
  password goes through the environment, never the command line. Files older than
  `BACKUP_KEEP_DAYS` are removed, but the newest is always kept. `pro-service backup`
  runs one by hand, and `deploy/deploy.sh` runs one before migrating.

## Consequences
Restarting the bot restarts the scheduler, so a job may run up to one interval late,
which is harmless for these jobs. If the jobs ever need more resources, `Scheduler` and
`build_jobs` can move unchanged to a separate `python -m pro_service.jobs` unit.
