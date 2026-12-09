# Changelog

All notable changes to this project are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the
project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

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

[Unreleased]: https://github.com/shamshodbekdev/pro-service/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/shamshodbekdev/pro-service/releases/tag/v0.1.0
