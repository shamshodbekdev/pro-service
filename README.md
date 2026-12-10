<div align="center">

# ✨ Pro Service

**A Telegram bot and Mini App for selling digital subscriptions**
Canva · CapCut · ChatGPT · Gemini · Claude · Figma · Adobe CC · iCloud+ · Prime Video · Duolingo · VPN

[![CI](https://github.com/shamshodbekdev/pro-service/actions/workflows/ci.yml/badge.svg)](https://github.com/shamshodbekdev/pro-service/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)
![aiogram](https://img.shields.io/badge/aiogram-3.x-2CA5E0?logo=telegram&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-13+-4169E1?logo=postgresql&logoColor=white)
![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)
![mypy](https://img.shields.io/badge/mypy-strict-1F5082)
![License](https://img.shields.io/badge/license-proprietary-lightgrey)

</div>

---

## Overview

Pro Service is a production-grade shop inside Telegram:

* a **bot** with a clean, message-editing interface in Uzbek, Russian and English;
* a **Mini App** that looks like a premium shop app (catalog, checkout, subscriptions,
  contest, support chat);
* a full **admin panel** in the same Mini App (dashboard, catalog, stock, orders, users,
  reviews, tickets, promo codes, contests, broadcasts, settings, audit log).

> **Stage 1 (current):** everything works end-to-end in **demo mode**: payments open a
> clearly labelled *TEST MODE* page and delivery sends fake credentials. **Stage 2**
> plugs in Payme/Click by implementing two provider classes and switching `.env`
> (see [Roadmap](#roadmap)).

## Features

<table>
<tr><td valign="top" width="50%">

**For customers**
- Mandatory channel subscription check (configurable)
- Language choice and registration (name + verified own phone)
- Catalog with categories, search, popular and new items, discount badges
- Product cards with stock left, sold count and rating
- Orders with a 15-minute payment window and promo codes
- Payme / Click (demo in Stage 1) with instant automatic delivery
- My subscriptions: expiry, days left, auto-renew, reminders 3 days and 1 day before
- Purchase history with filters and `BOT-123` lookup
- Real reviews (after delivery, moderated) with average ratings
- Referral contest: points, leaderboard, contest periods and prizes
- Support tickets with admin replies in the chat

</td><td valign="top">

**For admins**
- Dashboard: revenue, orders, users, conversion, charts, top products
- Multilingual catalog CRUD with drag-and-drop ordering and images
- Encrypted stock with bulk upload and low-stock alerts
- Orders: filters, status, manual delivery, refunds
- Users: search, ban, adjust points
- Review moderation and support inbox (chat UI)
- Promo codes and contests
- Broadcasts with audience filters, preview, scheduling and progress
- Settings: texts, channels, emoji registry, payment mode
- Roles (super admin / admin / support) and a full audit log

</td></tr>
</table>

**Why it's better than the typical shop bot:** navigation edits messages instead of
flooding the chat; prices are never cut off; every screen does exactly what its name
says; reviews are real; a full Mini App; one services layer, so the bot and the Mini
App always agree.

## Screenshots

Mini App at 390 px with demo data. More sizes (360/390/430) and pages are in
[`docs/screenshots/`](docs/screenshots/); regenerate them with `npm run screenshots`
(see `backend/scripts/demo_api.py`).

| Home (light) | Catalog (light) | Product (dark) | Profile (dark) |
|---|---|---|---|
| ![Home](docs/screenshots/home-390-light.png) | ![Catalog](docs/screenshots/catalog-390-light.png) | ![Product](docs/screenshots/product-390-dark.png) | ![Profile](docs/screenshots/profile-390-dark.png) |

Admin panel:

| Dashboard (desktop, dark) | Orders | Product editor | Broadcast |
|---|---|---|---|
| ![Dashboard](docs/screenshots/admin-dashboard-1280-dark.png) | ![Orders](docs/screenshots/admin-orders-390-light.png) | ![Product](docs/screenshots/admin-product-390-dark.png) | ![Broadcast](docs/screenshots/admin-broadcast-390-light.png) |

## Architecture

```mermaid
flowchart LR
  TG[Telegram] -->|webhook| OLS[OpenLiteSpeed + TLS]
  MA[Mini App] -->|HTTPS| OLS
  OLS -->|static| SPA[(React build)]
  OLS -->|/api| API[FastAPI]
  OLS -->|/tg-secret| BOT[aiogram bot]
  WRK[Worker · APScheduler]
  API & BOT & WRK --> S[[Shared services layer]]
  S --> PG[(PostgreSQL)] & R[(Redis)]
  S --> P{{Payment / Delivery providers}}
```

Clean layered design: `core → domain → db → services → adapters (bot, api, jobs)`.
More in [docs/architecture.md](docs/architecture.md) and the [ADRs](docs/adr/).

## Tech stack

| Area | Technology |
|---|---|
| Bot | Python 3.12, aiogram 3, Redis FSM and throttling |
| API | FastAPI, Uvicorn, pydantic v2 |
| Data | PostgreSQL, SQLAlchemy 2 (async) and asyncpg, Alembic |
| Jobs | asyncio scheduler inside the bot process, Redis locks (ADR-0013) |
| Mini App | React 18, Vite, TypeScript (strict), Tailwind CSS, TanStack Query, React Router, Framer Motion, i18next |
| Quality | uv, ruff, mypy `--strict`, pytest, ESLint, Prettier, Vitest, pre-commit, GitHub Actions |
| Runtime | systemd services behind OpenLiteSpeed (CyberPanel), no Docker |

## Quick start

```bash
git clone git@github.com:shamshodbekdev/pro-service.git && cd pro-service
cp .env.example .env               # BOT_TOKEN, DATABASE_URL, REDIS_URL, STOCK_ENCRYPTION_KEY …
make install                       # uv sync + npm ci
make migrate seed                  # schema + demo catalog
make bot                           # polling bot
make api                           # API on 127.0.0.1:8030
make webapp                        # Mini App dev server
```

Requirements: Python 3.12 with [uv](https://docs.astral.sh/uv/), Node 20+, PostgreSQL 13+ and Redis 6+.

## Configuration

All settings come from environment variables (`.env`). The full list is in [`.env.example`](.env.example).

| Variable | Required | Description |
|---|:-:|---|
| `BOT_TOKEN` | ✅ | Bot token from @BotFather. Switching bots means changing only this |
| `SUPER_ADMIN_IDS` | ✅ | Comma-separated Telegram ids with full admin rights |
| `DATABASE_URL` | ✅ | `postgresql+asyncpg://…` |
| `REDIS_URL` | ✅ | `redis://:password@host:port/db` |
| `STOCK_ENCRYPTION_KEY` | ✅ | Fernet key for stock credentials at rest |
| `PUBLIC_BASE_URL` | ✅ | Public HTTPS origin of the Mini App and webhook |
| `BOT_MODE` | | `polling` (dev) or `webhook` (prod) |
| `WEBHOOK_PATH_SECRET` / `WEBHOOK_SECRET_TOKEN` | prod | Webhook path and header secret |
| `PAYMENT_MODE` | | `demo` (Stage 1) or `live` (Stage 2) |
| `PAYME_*`, `CLICK_*` | Stage 2 | Provider credentials |

Business settings (brand name, texts, channels, order expiry, referral points, emoji,
payment methods) are edited at runtime in the **admin panel → Settings**.

## Project structure

```
backend/
  src/pro_service/
    core/        settings, logging, i18n, emoji registry, security, DI container
    domain/      enums and value objects (Money, OrderId)
    db/          models, repositories, unit of work
    services/    business use cases shared by bot and API
    payments/    PaymentProvider protocol + demo / payme / click
    delivery/    DeliveryProvider protocol + demo / stock
    bot/         aiogram routers, keyboards, middlewares, filters, states
    api/         FastAPI app, routers, schemas, initData auth
    jobs/        scheduler, jobs, database backup
    seed/        demo catalog
    cli.py       management commands
  migrations/    Alembic
  locales/       uz / ru / en
  tests/         unit / integration
webapp/          React Mini App (user + lazy-loaded /admin)
deploy/          systemd units, OpenLiteSpeed snippet, setup and deploy scripts
docs/            architecture, ADRs, API, deployment, screenshots
```

## Testing

```bash
make check          # ruff + mypy + ESLint + tsc + all tests
make test           # pytest with coverage (+ Vitest)
```

Integration tests run against a real PostgreSQL in a throw-away schema (ADR-0008),
so locking and constraint behaviour is tested for real. Coverage target for
`services/` is ≥ 80 %.

## Deployment

Production runs as systemd services behind OpenLiteSpeed on a CyberPanel server. See
[docs/deployment.md](docs/deployment.md) for setup, the vhost proxy config, deploys,
backups and **how to switch to the client's bot token** (edit `.env` and restart).

## Roadmap

- [x] **Phase 1:** foundation (tooling, CI, schema, i18n, seed)
- [x] **Phase 2:** bot user flows with demo payment and delivery
- [x] **Phase 3:** API and user Mini App
- [x] **Phase 3.5:** ordinary bot UX, premium emoji, Mini App redesign (light/dark)
- [x] **Phase 4:** admin Mini App, admin bot features, notifications, broadcasts
- [x] **Phase 5:** jobs, hardening, test coverage, docs, deploy scripts
- [x] **Phase 6:** production deploy (webhook, menu button), `v1.0.0-demo`
- [ ] **Stage 2:** real Payme and Click providers, automatic delivery via provider APIs

## License

Proprietary. All rights reserved. See [LICENSE](LICENSE).
