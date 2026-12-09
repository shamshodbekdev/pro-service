# Contributing

## Workflow

1. Branch from `main`: `feat/<topic>`, `fix/<topic>`, `chore/<topic>`.
2. Make small, atomic commits using [Conventional Commits](https://www.conventionalcommits.org/):
   `feat(bot): …`, `fix(api): …`, `refactor(services): …`, `test: …`, `docs: …`,
   `chore: …`, `ci: …`. Add a body when the *why* isn't obvious.
3. Every commit must build and pass `make check`.
4. Open a pull request using the template. Merge to `main` with `--no-ff`.
5. Releases are tagged `vMAJOR.MINOR.PATCH` and recorded in `CHANGELOG.md`.

## Local setup

```bash
cp .env.example .env          # fill in BOT_TOKEN, DATABASE_URL, REDIS_URL, keys
make install
make migrate seed
make bot      # terminal 1: polling bot
make api      # terminal 2: API on :8030
make webapp   # terminal 3: Mini App dev server on :5173
```

`pre-commit install` enables the same checks on every commit.

## Code rules

* Handlers and routers contain **no business logic**. They call services.
* Money is `int` tiyin via `Money`, never float.
* Every user-facing string goes through i18n and exists in **uz, ru and en**
  (`tests/unit/test_i18n_config.py` enforces it).
* Model changes need an Alembic migration. CI runs `alembic check`.
* Navigation in the bot **edits** the current message; new messages only for new events.
* Never log or commit secrets, tokens, phone numbers or server addresses.

## Tests

* `tests/unit`: pure logic, no I/O.
* `tests/integration`: real PostgreSQL in an isolated schema (see ADR-0008).
* Target: at least 80 % coverage for `services/`.
