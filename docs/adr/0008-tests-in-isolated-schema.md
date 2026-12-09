# 0008. Integration tests in an isolated PostgreSQL schema

- Status: Accepted
- Date: 2026-12-10

## Context
Order, stock and referral logic depends on PostgreSQL behaviour (row locks,
`SKIP LOCKED`, partial unique indexes). SQLite would hide real bugs. The application's
database role cannot create databases.

## Decision
Integration tests create a schema `test_<random>`, run the real Alembic migrations into
it, set `search_path` for the test engine, truncate between tests and drop the schema
at the end. `TEST_DATABASE_URL` selects the database (CI uses a disposable
`postgres:13` service).

## Consequences
Tests exercise the real migrations and real locking semantics, in parallel with the app
and without touching its tables.
