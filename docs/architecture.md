# Architecture

## Overview

```mermaid
flowchart LR
  subgraph Telegram
    U[User / Admin]
    TG[Bot API]
  end
  U -- chats --> TG
  U -- opens Mini App --> OLS

  subgraph Server["Server (systemd, 127.0.0.1 only)"]
    OLS[OpenLiteSpeed<br/>TLS by CyberPanel]
    DR[(Mini App build<br/>document root)]
    API[pro-service-api<br/>FastAPI :8030]
    BOT[pro-service-bot<br/>aiogram :8031]
    WRK[scheduler + broadcaster<br/>inside the bot]
    PG[(PostgreSQL)]
    RD[(Redis :6382)]
  end

  TG -- webhook /tg-secret --> OLS
  OLS -- static + SPA fallback --> DR
  OLS -- /api/* --> API
  OLS -- /tg-secret --> BOT
  API & BOT & WRK --> SVC[[services layer]]
  SVC --> PG
  SVC --> RD
  SVC -- notifications --> TG
```

The bot (with its scheduler) and the API are **thin adapters** over one shared `services`
layer, so the bot and the Mini App always show the same data and enforce the same rules.

## Layers

| Layer | Package | Responsibility |
|---|---|---|
| Core | `core/` | settings, logging, i18n, emoji registry, security (initData, Fernet), exceptions, composition root |
| Domain | `domain/` | enums and value objects (`Money`, `OrderId`), no I/O |
| Persistence | `db/` | SQLAlchemy models, repositories, Unit of Work, sessions |
| Services | `services/` | business use cases: catalog, orders, payments, delivery, subscriptions, referral, reviews, support, broadcast, stats, audit |
| Providers | `payments/`, `delivery/` | pluggable `PaymentProvider` / `DeliveryProvider` implementations |
| Adapters | `bot/`, `api/`, `jobs/` | Telegram handlers, HTTP routers, scheduled jobs. **No business logic.** |

Rules:
* Adapters call services; services call repositories through a Unit of Work.
* Services never import aiogram or FastAPI.
* Errors are `AppError` subclasses with an i18n `code`; adapters translate them.

## Data model

```mermaid
erDiagram
  users ||--o{ orders : places
  users ||--o{ subscriptions : owns
  users ||--o{ support_tickets : opens
  users ||--o{ referral_events : "earns (referrer)"
  users |o--o{ users : "invited by"
  users ||--o| admins : "may be"
  categories ||--o{ products : contains
  products ||--o{ stock_items : "has stock"
  products ||--o{ orders : "sold in"
  products ||--o{ reviews : "reviewed in"
  orders ||--o{ payments : "paid by"
  orders ||--o| stock_items : "delivers"
  orders ||--o| subscriptions : creates
  orders ||--o| reviews : "rated in"
  orders ||--o| promo_redemptions : uses
  promo_codes ||--o{ promo_redemptions : ""
  promo_codes }o--o{ products : "limited to"
  contests ||--o{ referral_events : "counted in"
  support_tickets ||--o{ ticket_messages : contains
```

Key invariants enforced by the database:

| Invariant | Mechanism |
|---|---|
| A stock item is sold at most once | row lock with `FOR UPDATE SKIP LOCKED` + unique `stock_items.order_id` |
| Payment callbacks are idempotent | `UNIQUE (provider, external_id)` on `payments` |
| One referral "registered" award per invited user | partial unique index on `referral_events(referee_id) WHERE kind='registered'` |
| One "purchase" award per order | partial unique index on `referral_events(order_id) WHERE kind='purchase'` |
| One review per order | unique `reviews.order_id` |
| Promo used once per order | unique `promo_redemptions.order_id` |
| No negative prices, valid ratings, sane percents | `CHECK` constraints |

## Order lifecycle

```mermaid
stateDiagram-v2
  [*] --> pending: create order (price + promo snapshot)
  pending --> paid: provider confirms (webhook / demo confirm)
  pending --> expired: 15 min passed (expire_orders job)
  pending --> cancelled: user cancels
  paid --> delivered: stock item reserved + sent
  paid --> refunded: admin refund
  delivered --> refunded: admin refund
  delivered --> [*]
```

`paid → delivered` runs in the same transaction as the payment confirmation. After
commit: notifications, referral points, subscription creation and stats.

## Payments and delivery: Stage 2 readiness

```mermaid
classDiagram
  class PaymentProvider {
    <<protocol>>
    +name: str
    +create_payment(order, method) PaymentIntent
    +parse_webhook(request) PaymentEvent
    +refund(payment) None
  }
  PaymentProvider <|.. DemoPaymentProvider
  PaymentProvider <|.. PaymeProvider : Stage 2
  PaymentProvider <|.. ClickProvider : Stage 2
  class DeliveryProvider {
    <<protocol>>
    +deliver(order, uow) Delivery
  }
  DeliveryProvider <|.. StockDeliveryProvider
  DeliveryProvider <|.. DemoDeliveryProvider
```

`PAYMENT_MODE` (env) selects the provider registry. Switching to live payments means
implementing the Payme/Click classes and setting `PAYMENT_MODE=live` plus credentials.
No service code changes.

## Security

* Mini App requests carry `Authorization: tma <initData>`. The API validates the HMAC
  (secret = `HMAC_SHA256("WebAppData", bot_token)`) and rejects data older than 24 h.
  The user id is taken **only** from validated initData.
* Admin endpoints check the role on every request: super admins from `SUPER_ADMIN_IDS`,
  others from the `admins` table.
* The webhook lives on an unguessable path and requires `X-Telegram-Bot-Api-Secret-Token`.
* Stock credentials are Fernet-encrypted at rest. Secrets only in `.env`.
* Redis-based throttling in the bot and rate limits on the API.
