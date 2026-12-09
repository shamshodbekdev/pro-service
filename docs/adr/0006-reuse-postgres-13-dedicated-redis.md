# 0006. Reuse PostgreSQL 13, dedicated Redis instance

- Status: Accepted
- Date: 2026-12-10

## Context
The brief asked for PostgreSQL 16, but the server already runs PostgreSQL 13 for other
projects and memory is tight. The shared Redis on 6379 belongs to other services and
requires a password we don't own.

## Decision
* Use the existing **PostgreSQL 13** cluster with a dedicated role and database
  (`pro_service`). Everything we rely on (JSONB, partial unique indexes,
  `FOR UPDATE SKIP LOCKED`, `ON CONFLICT`) is available in 13. CI tests against
  `postgres:13` to match production.
* Run a **dedicated Redis** (`pro-service-redis.service`, `127.0.0.1:6382`, 96 MB,
  `volatile-lru`, password-protected, FLUSHALL/CONFIG disabled). Config lives in
  `deploy/redis/`. The password lives outside the repo.

## Consequences
No new database packages. The app is isolated from other tenants' Redis data.
Upgrading to PostgreSQL 16 later needs no code changes.
