# Deployment

> The complete guide lands in Phase 5/6. Until then the bot runs in polling mode as the
> `pro-service-bot` systemd unit.

## Services

| Unit | Purpose | Listens |
|---|---|---|
| `pro-service-redis` | dedicated Redis (ADR-0006) | 127.0.0.1:6382 |
| `pro-service-bot` | aiogram bot | 127.0.0.1:8031 (webhook mode) |
| `pro-service-api` | FastAPI | 127.0.0.1:8030 |
| `pro-service-worker` | scheduled jobs | none |
