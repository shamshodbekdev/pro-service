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
  [*] --> awaiting_payment: create order (price, promo and card snapshot)
  awaiting_payment --> pending_review: receipt sent
  awaiting_payment --> expired: payment window passed (expire_orders)
  awaiting_payment --> cancelled: customer cancels
  pending_review --> paid: admin approves (first admin wins)
  pending_review --> rejected: admin rejects with a reason
  rejected --> pending_review: new receipt
  rejected --> expired: window passed
  rejected --> cancelled: customer cancels
  paid --> delivered: stock item / manual credentials
  paid --> delivering: Bitrefill purchase started
  delivering --> delivered: code received
  paid --> needs_attention: out of stock
  delivering --> needs_attention: balance, unavailable, API down, timeout
  needs_attention --> delivered: retry / manual delivery
  delivered --> refunded: admin refund
  needs_attention --> refunded: admin refund
  delivered --> [*]
```

An order under review never expires: the money may already be on the card. Approval
records a `manual` payment and runs the paid flow in one transaction: promo, delivery
from stock, subscription, referral points and stats. Bitrefill purchases and
notifications run after the commit. See ADR-0015 and ADR-0016.

## Payments and delivery

```mermaid
classDiagram
  class DeliveryProvider {
    <<protocol>>
    +kind: DeliveryType
    +deliver(uow, order) Delivery | None
  }
  DeliveryProvider <|.. StockDeliveryProvider
  DeliveryProvider <|.. BitrefillDeliveryProvider : after commit, polled
  DeliveryProvider <|.. ManualDeliveryProvider : admin types it
  class PaymentProvider {
    <<protocol>>
    +create_payment(order, method) PaymentIntent
    +parse_webhook(request) PaymentEvent
  }
  PaymentProvider <|.. PaymeProvider : Stage 2
  PaymentProvider <|.. ClickProvider : Stage 2
```

`CheckoutService` picks the provider by the product's `delivery_type`.
`FulfillmentService` owns everything after payment that can fail or take time:
Bitrefill purchases and polling, retries, manual delivery and refunds. It reports to
listeners (the bot notifier). Payme/Click will call the same paid path as an approved
receipt.

## Security

* Mini App requests carry `Authorization: tma <initData>`. The API validates the HMAC
  (secret = `HMAC_SHA256("WebAppData", bot_token)`) and rejects data older than 24 h.
  The user id is taken **only** from validated initData.
* Admin endpoints check the role on every request: super admins from `SUPER_ADMIN_IDS`,
  others from the `admins` table.
* The webhook lives on an unguessable path and requires `X-Telegram-Bot-Api-Secret-Token`.
* Stock credentials are Fernet-encrypted at rest. Secrets only in `.env`.
* Redis-based throttling in the bot and rate limits on the API.
