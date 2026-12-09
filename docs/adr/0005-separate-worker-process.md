# 0005. Background jobs in a separate worker process

- Status: Accepted
- Date: 2026-12-10

## Context
We need scheduled work: expiring unpaid orders, subscription reminders (3 days and 1 day
before), auto-renew offers, contest status changes, scheduled and rate-limited
broadcasts, low-stock checks and a daily `pg_dump`.

## Decision
Run APScheduler 3 in its own systemd service, `pro-service-worker`, rather than inside
the API or bot process. Jobs are idempotent and guarded by Redis locks.

## Why not inside the API?
* Scaling uvicorn to more than one worker would duplicate every job.
* A long broadcast (thousands of `sendMessage` calls at ~25 msg/s) or a backup must not
  compete with request latency.
* The worker can be restarted (e.g. after changing broadcast logic) without dropping
  API requests or webhook updates.

## Consequences
One more small process (~60 MB RSS). Jobs talk to Telegram through the shared
`Notifier` using the bot token. They don't depend on the bot process.
