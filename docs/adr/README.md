# Architecture Decision Records

We record significant decisions as short ADRs ([Michael Nygard's format](https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions)).
Each ADR is immutable once accepted; a change of mind is a new ADR that supersedes the old one.

| # | Title | Status |
|---|---|---|
| [0001](0001-record-architecture-decisions.md) | Record architecture decisions | Accepted |
| [0002](0002-native-systemd-and-openlitespeed.md) | Native systemd services behind OpenLiteSpeed, no Docker | Accepted |
| [0003](0003-money-and-order-ids.md) | Money as integer tiyin, public order ids `BOT-<n>` | Accepted |
| [0004](0004-custom-emoji-fallback.md) | Custom (premium) emoji with automatic fallback | Accepted, amended by 0011 |
| [0005](0005-separate-worker-process.md) | Background jobs in a separate worker process | Accepted |
| [0006](0006-reuse-postgres-13-dedicated-redis.md) | Reuse PostgreSQL 13, dedicated Redis instance | Accepted |
| [0007](0007-json-i18n-catalogs.md) | JSON i18n catalogs | Accepted |
| [0008](0008-tests-in-isolated-schema.md) | Integration tests in an isolated PostgreSQL schema | Accepted |
| [0009](0009-bot-navigation-ux.md) | Bot navigation: edit in place, one live screen | Partly superseded by 0011 |
| [0010](0010-mini-app-architecture.md) | Mini App: initData auth, server-side localization, static SPA | Accepted |
| [0011](0011-premium-emoji-and-ordinary-bot-ux.md) | Ordinary bot behaviour, premium emoji, Mini App design system | Accepted |
| [0012](0012-admin-panel-and-broadcasts.md) | Admin panel, audited admin API, broadcasts in the bot process | Accepted |
| [0013](0013-scheduled-jobs-in-the-bot-process.md) | Scheduled jobs: a small scheduler inside the bot process | Accepted |
| [0014](0014-webhook-behind-openlitespeed.md) | Telegram webhook behind OpenLiteSpeed | Accepted |
| [0015](0015-manual-card-payments.md) | Manual card-transfer payments confirmed by an admin | Accepted |
| [0016](0016-bitrefill-delivery.md) | Delivery types and Bitrefill purchases | Accepted |
- [0017 Pricing engine](0017-pricing-engine.md)
