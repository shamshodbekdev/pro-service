# Changelog

All notable changes to this project are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the
project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]
- HUMO automatic payments: backend ready, inactive; see docs/ROADMAP.md.

## [1.2.0] - 2026-12-12

### Added
- Pricing engine (ADR-0017) and the admin «Narxlar / Pricing» page:
  - $ and so'm cost, rate, markup or manual mode, profit, availability;
  - filters, search and sort, live preview, bulk markup, price history;
  - rate panel (Central Bank auto or manual, buffer, «Refresh now»);
  - rounding, nice ending and minimum-profit guard, with unprofitable alerts.
- Bitrefill sync, scheduled and «Sync now»: cost, packages, availability (hide or «vaqtincha mavjud emas»), admin alerts.
- Live price, availability and balance check before every Bitrefill purchase; a cost rise over the tolerance goes to needs_attention with «Buy at the new price».
- Card label; card strategy (primary, round robin, least loaded).

### Changed
- `usd_uzs_rate` and `card_rotation` settings were replaced by the pricing settings and `card_strategy` (data migrated).
- Payment confirmation text: «To'lov qabul qilindi ✅».

## [1.1.0] - 2026-12-11

The shop goes live: customers pay by card transfer, an admin confirms the receipt, and
products are delivered from stock, bought from Bitrefill, or delivered by hand. Test
mode is gone.

### Added
- Manual card-transfer payments (ADR-0015). The order screen shows the exact amount,
  the card (one-tap copy), holder and type, instructions and the time limit. The receipt
  is a photo or PDF, from the bot («📎 Chekni yuborish») or the Mini App (upload). Every
  admin gets it at once with ✅ Approve / ❌ Reject. The first admin wins (row lock),
  and all copies show who decided. Rejection asks for a reason (quick picks or custom),
  shown to the customer in their language, who can resend or cancel. Waiting receipts
  are re-announced after a configurable time.
- New order statuses: `awaiting_payment`, `pending_review`, `delivering`, `rejected`
  and `needs_attention`, with labels and colours in the bot, Mini App and admin panel
  (uz/ru/en).
- Admin panel **Payments**: receipt queue with image/PDF preview, approve/reject,
  filters, history, search, and a pending badge in the menu and on the dashboard.
- Payment cards (super admin): add, edit, disable, delete, primary or rotation; numbers
  masked in lists. Payment settings: payment window, reminder interval, instruction text
  per language.
- Delivery type per product: `stock`, `bitrefill` or `manual` (ADR-0016).
- Bitrefill delivery (API v2, Personal key, paid from balance). Exactly one purchase per
  order, with an encrypted audit trail of Bitrefill's answers. Only requests that never
  left are retried; anything ambiguous needs an explicit admin decision. Completion by
  polling. Codes arrive as a new protected message and stay in the order history.
- Bitrefill key management (super admin): stored encrypted, shown masked, connection
  test (ping + balance), replace, remove (falls back to `.env`). No restart needed;
  audited without the key. Balance on the dashboard; low-balance alert to super admins.
- Product linking: search the Bitrefill catalog, pick a package, see cost and estimated
  margin (manual USD rate).
- Needs-attention handling: the customer gets a calm «being prepared» message; admins
  get the reason with Retry / Deliver manually / Refund, in the bot and the panel.
- `pro-service cleanup-demo [--dry-run]`: transactional removal of Stage-1 demo orders,
  payments, subscriptions, reviews, referral points and demo stock.
- Jobs: `remind_receipts`, `poll_bitrefill`, `recover_bitrefill`,
  `check_bitrefill_balance`.
- Docs: Bitrefill integration notes, ADR-0015, ADR-0016, payment flow diagram, operations
  guide for going live.

### Changed
- `PAYMENT_MODE=manual` is the production mode and the default. `demo` no longer exists;
  `live` stays refused until Payme/Click (Stage 2).
- The default payment window is 30 minutes.
- Products delivered by Bitrefill or by hand are always shown as available.
- `pro-service seed` no longer adds fake stock unless `--demo-stock` is given.

### Removed
- Test mode everywhere: the «TEST REJIMI» badge, the demo payment page, demo payment and
  delivery providers, and the `/pay` and `/payments/demo/*` endpoints.

### Security
- Receipts are type-checked by content, limited to 10 MB, stored with mode 0600 outside
  the web root, and served only to admins with `Cache-Control: no-store`.
- Bitrefill ids are sent as single URL path segments.

## [1.0.0-demo] - 2026-12-10

Stage 1 is complete: the bot, the user and admin Mini Apps, demo payments, scheduled jobs
and backups run in production. Live Payme/Click payments are Stage 2.

### Added
- Webhook mode in production (ADR-0014). OpenLiteSpeed proxies the secret path to the
  bot on 127.0.0.1:8031, and the bot also checks Telegram's secret header. The webhook is
  registered on each start, once the listener is up.
- `pro-service bot-status`: the webhook, queue, last delivery error and menu button that
  Telegram has on record, with the secret path masked. `deploy.sh` runs it after each
  deploy.
- `deploy/smoke.sh`: public smoke test (health, Mini App shell and headers, SPA links,
  refused unauthenticated API and webhook requests).
- Operations guide: handing the shop over to the client's bot.

### Changed
- Settings refuse webhook mode with placeholder or malformed secrets or a non-HTTPS URL.
  They also refuse `PAYMENT_MODE=live` while Payme/Click are Stage 2 placeholders,
  instead of failing at checkout.

### Fixed
- Interval jobs took their first run time from the wall clock instead of the
  scheduler's clock (only tests noticed).

## [0.5.1] - 2026-12-10

### Changed
- The admin panel loads as separate chunks, so customers never download it. React and the
  other libraries are split into long-cached chunks. The app chunk went from 632 KB to
  118 KB.
- Scheduled jobs log a line only when they did something (idle runs at debug level).

## [0.5.0] - 2026-12-10

### Added
- Scheduled jobs in the bot process (ADR-0013), each under a Redis lock. A failure is
  reported to super admins.
  - Unpaid orders expire after 15 minutes: stock is released and the order's pay buttons
    become «Choose again».
  - Subscription reminders 3 days and 1 day before the end, with one-tap «Renew now».
    The text mentions auto-renew when it is on.
  - Ended subscriptions are marked expired and the user is told. A renewed period ends
    silently.
  - Daily `pg_dump` backup at 03:30 Tashkent with rotation (`BACKUP_KEEP_DAYS`).
    `pro-service backup` runs one by hand.
- `deploy/deploy.sh`: one-command update (locked dependencies, backup, migrations, seed,
  Mini App, restart, health check). `make deploy` and `make backup`.
- `docs/operations.md`: services, jobs, backups and restore, common tasks, limits.

### Security
- Failed Mini App logins are limited to 30 per minute per IP address. `X-Forwarded-For`
  is trusted only from the local proxy.
- API responses carry `X-Content-Type-Options: nosniff` and `Referrer-Policy: no-referrer`.
- CI fails below 80% backend test coverage (currently 85%).

## [0.4.1] - 2026-12-10

### Changed
- `/start` sends one message: the greeting with the reply keyboard, pointing to the
  chat's menu button that opens the shop. A message can't carry both a reply keyboard
  and inline buttons, and a Mini App opened from a reply-keyboard button gets no
  `initData`, so the separate "Main menu" message and inline shop button are gone.
- Premium emoji, checked frame by frame: a line-style house for Home, a phone handset,
  a receipt for purchase history, a briefcase for "my subscriptions" (stock keeps the
  box), a stopwatch for the payment timer, flying banknotes for money, a ⚠ triangle for
  warnings, straight arrows for next/previous, a coupon for promo codes, and an
  hourglass that doesn't flip edge-on. Emoji that rotate into an unreadable shape are
  avoided.
- The seeder moves database rows that still hold a replaced default emoji to the new
  one. Entries edited by an admin are kept.

## [0.4.0] - 2026-12-10

### Added
- Admin panel in the Mini App (`/admin`): dashboard with a 14-day revenue chart, top
  products, low-stock list and "needs attention" counters; orders with search, filters,
  cancel, refund, manual delivery and notes; products with editing, creation and stock
  upload; users with ban and points; promo codes; banners; review moderation; support
  tickets with chat; broadcasts with audience selection, progress and stop; runtime
  settings, categories and the emoji registry; admins and audit log for super admins.
  The sidebar becomes a drawer on phones, and light/dark is shared with the shop.
- Admin API `/api/v1/admin/*` with role checks (support < admin < super admin) and an
  audit trail (ADR-0012).
- Broadcaster in the bot process: resumable, rate-limited, reports to the creator.
- `/admin` bot command with a live summary and buttons into the panel. Staff see an
  "Admin panel" entry in Profile.
- Admin screenshots in `docs/screenshots/` (390 px, both themes, plus 1280 px).

### Fixed
- Grid cards no longer overflow on narrow screens when names are long.

## [0.3.5] - 2026-12-10

### Changed
- The bot behaves like an ordinary Telegram bot: messages are never deleted, inline
  buttons edit only their own message, every callback is answered, and important events
  are always new messages. Old order buttons are removed after payment (ADR-0011).
- Plain persistent reply keyboard with the new seven-row layout (uz/ru/en).
- Inline buttons coloured by meaning (success/danger/primary; Back unstyled).
- `/start` welcome has an "Open shop" Mini App button.
- Premium custom emoji are on by default, with 63 verified ids for menus, statuses,
  categories and brands. Custom emoji are turned off only after three rejections in a row.
- Mini App redesign: light and dark themes (System/Light/Dark in Profile, remembered
  per user), real brand logos, lucide icons, a bottom tab bar with a new Catalog tab
  (search, category chips, sorting), skeletons, and a sticky price and buy bar.

### Added
- `pro-service emoji-check [--send CHAT_ID]` command.
- `backend/scripts/demo_api.py` and `npm run screenshots`. Screenshots are in
  `docs/screenshots/`.
- Tests: no `deleteMessage`, all callbacks answered, keyboard layout and styles, emoji
  registry and fallback, seeder emoji ids.

### Fixed
- Banner gradients (stored as Tailwind classes) now render in the Mini App.
- The subscription progress bar shows time left, matching the bot.

## [0.3.0] - 2026-12-10

### Added
- FastAPI app (`pro-service-api` unit, one uvicorn worker on 127.0.0.1:8030):
  Telegram `initData` authentication, localized JSON errors, per-user rate limits,
  request ids, health check.
- User API: config, profile, catalog with search/sort/variants, promo quotes, orders,
  demo payment, credentials, subscriptions with auto-renew and renewal, referral contest,
  reviews, support tickets. Stage-2 webhook endpoints reserved.
- Mini App (React 18, Vite, Tailwind, TanStack Query/Router, Framer Motion, i18next):
  home with banners, categories and popular items; search; category lists with sorting;
  product page with durations, promo code and auto-renew; order page with a countdown;
  TEST MODE checkout page; orders, subscriptions, profile with language switch,
  contest and leaderboard, reviews, support chat. Telegram BackButton and haptics.
- OpenLiteSpeed managed vhost block (API proxy, immutable assets, CSP) and a
  publish script that writes the build as the site user.
- CI job for the Mini App (ESLint, tsc, Vitest, build).
- ADR-0010 and `docs/api.md`.

## [0.2.0] - 2026-12-10

### Added
- Payment provider protocol with a registry bounded by `PAYMENT_MODE`; demo provider;
  Payme and Click stubs with Stage-2 TODOs.
- Delivery provider protocol; stock delivery with `FOR UPDATE SKIP LOCKED`
  reservation; demo delivery that flags test mode.
- Services: accounts (registration, own-phone check, roles), catalog (categories,
  search, popular), checkout (orders with stock reservation, promo codes, 15-minute
  expiry, idempotent payment handling, delivery, subscriptions, referral points),
  subscriptions (auto-renew, renewal from current expiry), reviews (delivered orders
  only, moderated), support tickets, referral leaderboard and contests, profile stats.
- Telegram bot (aiogram 3): channel check, language, registration, deep links
  (`ref_<id>`, `product_<id>`), catalog, product cards with stock/sold/rating, buy flow,
  demo payment, delivery with copy-protected credentials, purchase history with
  filters and `BOT-123` lookup, profile, subscriptions with progress bars, reviews,
  contest and rating, support chat with admin replies, language switch.
- Coloured buttons (`style`) everywhere; custom emoji with automatic fallback.
- Redis FSM storage, per-user throttling, global error handler with admin alerts,
  "bot blocked" handling.
- `pro-service-bot` systemd unit (polling during development).
- End-to-end bot flow tests in uz/ru/en with a recording Bot API session.

### Fixed
- Unit of Work no longer expires loaded objects on exit.
- Row locks no longer touch outer-joined eager relationships.

## [0.1.0] - 2026-12-10

### Added
- Repository foundation: uv-managed Python 3.12 backend, ruff, mypy (strict), pytest,
  pre-commit, Makefile, EditorConfig, GitHub Actions CI with PostgreSQL 13 and Redis.
- Typed settings via pydantic-settings with every variable documented in `.env.example`.
- structlog logging (JSON in production) with secret redaction.
- Domain value objects `Money` (integer tiyin) and `OrderId` (`BOT-<n>`).
- Complete PostgreSQL schema (users, admins, catalog, stock, orders, payments,
  subscriptions, promo codes, reviews, referrals, contests, support, broadcasts,
  settings, emoji registry, audit log) with the initial Alembic migration.
- Unit of Work and repositories.
- i18n catalogs for Uzbek, Russian and English, with a consistency test.
- Emoji registry with custom emoji support and automatic fallback.
- Mini App `initData` validation and Fernet encryption for stock items.
- Idempotent `pro-service seed` command with the demo catalog (6 categories,
  31 products, encrypted demo stock, banners, promo code, contest).
- Dedicated Redis instance configuration and systemd unit.
- Documentation: architecture, ADR 0001–0008.

[Unreleased]: https://github.com/shamshodbekdev/pro-service/compare/v1.1.0...HEAD
[1.1.0]: https://github.com/shamshodbekdev/pro-service/compare/v1.0.0-demo...v1.1.0
[0.3.0]: https://github.com/shamshodbekdev/pro-service/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/shamshodbekdev/pro-service/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/shamshodbekdev/pro-service/releases/tag/v0.1.0
