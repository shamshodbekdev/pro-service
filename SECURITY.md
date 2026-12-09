# Security Policy

## Reporting a vulnerability

Please **do not open a public issue**. Report vulnerabilities privately through
[GitHub Security Advisories](https://github.com/shamshodbekdev/pro-service/security/advisories/new).
We aim to acknowledge reports within 72 hours.

## Scope and measures

* **Mini App auth:** every API call validates Telegram `initData` (HMAC-SHA256 with the
  bot token, max age 24 h). User ids from the client are never trusted.
* **Admin access:** role checks on the server for every admin request. All admin actions
  are written to the audit log.
* **Webhook:** secret URL path plus `X-Telegram-Bot-Api-Secret-Token` verification.
* **Payments:** idempotent processing keyed by provider transaction id.
* **Stock credentials:** encrypted at rest with Fernet (`STOCK_ENCRYPTION_KEY`).
* **Secrets:** only in the server's `.env` (mode 640). Never committed. `.env.example`
  documents the variables with placeholders.
* **Abuse protection:** per-user throttling in the bot and rate limits on the API.

## Supported versions

Only the latest release on `main` receives security fixes.
