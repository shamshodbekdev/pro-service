# Bitrefill integration

Pro Service buys gift cards and top-ups from [Bitrefill](https://www.bitrefill.com/) with
the **Personal API** (API v2) and pays from the account balance. This page lists every
endpoint and field we use. It was written from Bitrefill's API documentation
(`docs.bitrefill.com`, API v2 reference and guides). Nothing undocumented is relied on.
Decisions are in [ADR-0016](../adr/0016-bitrefill-delivery.md); the code is in
`backend/src/pro_service/bitrefill/` and `delivery/bitrefill/`.

## Access

| | |
|---|---|
| Base URL | `https://api.bitrefill.com/v2` (`BITREFILL_BASE_URL`) |
| Auth | `Authorization: Bearer <personal API key>` |
| Key | Admin panel → Settings → Bitrefill (stored Fernet-encrypted). `BITREFILL_API_KEY` in `.env` is the fallback |
| Unauthenticated | `401 {"message": "...", "status": "no_token"}` |

Responses wrap the payload in `{"data": ...}`; errors carry `message` and, for business
errors, `error_code`.

## Endpoints used

| Method & path | Purpose | Rate limit (documented) | Retries |
|---|---|---|---|
| `GET /ping` | connection test (`data.message == "pong"`) | 1 per 3 s | GET policy |
| `GET /accounts/balance` | `data.balance`, `data.currency`: dashboard, low-balance alert, connection test | 60 per 10 min | GET policy |
| `GET /products/search?q=&limit=` | admin product linking (`limit` ≤ 50) | | GET policy |
| `GET /products?country=&start=&limit=` | catalog page by country | | GET policy |
| `GET /products/{id}` | packages and prices of a linked product | | GET policy |
| `POST /invoices` | **the purchase** | | see below |
| `GET /invoices/{id}` | purchase status polling | 60 per 10 min | GET policy |
| `GET /orders/{id}` | redemption info (the code) | | GET policy |

`POST /invoices/{id}/pay` is documented for invoices created without `auto_pay`. We
always send `auto_pay: true`, so we never call it.

### Product fields read

`id`, `name`, `country_code`, `country_name`, `currency`, `image`, `in_stock`,
`packages[]` and `range`. A package has `package_id` (or `id`), `value` and `price`. The
OpenAPI schema shows `packages` as a single object, while the examples show a list, so
both are accepted. `range` has `min`, `max`, `step` and `price_rate`, for products that
take any amount. A package without an id is addressed as `<product_id><&><value>`, as
the docs show.

### Purchase request

```json
POST /invoices
{
  "products": [{"product_id": "steam-usa", "package_id": "steam-usa<&>10", "quantity": 1}],
  "payment_method": "balance",
  "auto_pay": true
}
```

A product linked by amount sends `"value": <number>` instead of `package_id`. Fields read
from the answer: `data.id`, `data.status`, `data.orders[]`. An order is an id or an
object with `id`/`order_id` and `status`.

### Statuses

| Invoice `status` | Meaning for us |
|---|---|
| `unpaid`, `payment_detected`, `payment_confirmed`, `pending`, `not_delivered` | keep polling |
| `complete` | read each order |
| `denied`, `payment_error`, `blocked` | failed: the order needs attention |

| Order `status` | Meaning |
|---|---|
| `created`, `payment_detected`, `processing` | keep polling |
| `delivered` | read `redemption_info` |
| `failed`, `refunded` | failed (`unavailable_product`) |

`redemption_info` is an object in the guides (`code`, `pin`, `link`, `instructions`,
`expiration_date`, `extra_fields`, `barcode_value`) and a string in the schema. Both are
accepted. The customer gets plain text: code, `PIN: …`, link, `key: value` extras,
instructions and `⏳ expiry`.

### Errors

| HTTP / `error_code` | Our code | Order |
|---|---|---|
| `balance_too_low`, 403 "Not enough funds" | `balance_too_low` | needs attention; retry after top-up |
| `out_of_stock`, `not_found`, `invalid_package_id`, `invalid_value`, `invalid_quantity`, `unsupported_operator` | `unavailable_product` | needs attention |
| 401 | `unauthorized` | needs attention; check the key |
| 403 (other) | `forbidden` | needs attention |
| 429 (`X-RateLimit-Reset`) | `rate_limited` | retried after the reset (max 30 s), then attention |
| 5xx, network | `api_down` / `uncertain` | see retry policy |

## Retry and idempotency

Bitrefill has **no idempotency key**, so we provide our own guarantee:

1. One `bitrefill_purchases` row per order (unique `order_id`). It is committed with
   status `creating` **before** `POST /invoices` is sent.
2. Reads (`GET`) retry on network errors, 5xx and 429 (3 retries, exponential backoff).
3. `POST /invoices` retries only when the request provably never left: connect errors,
   connect timeouts and 429. A read timeout, a 5xx or an unreadable answer after sending
   makes the purchase `uncertain`. It is **never repeated automatically**. An admin checks
   the Bitrefill account and may press «Buy again anyway» (`force`).
4. Once an invoice id is stored, a retry only polls it. Even a forced retry never buys
   again.
5. A row stuck in `creating` for 10 minutes (a crash mid-call) becomes `uncertain`
   (`recover_bitrefill` job) and admins are alerted.

## Completion

Webhooks exist for Personal API keys but are not signed, so we **poll**. After the
purchase the bot checks 4 times (3 + 5 + 8 + 12 s). Then `poll_bitrefill` (every 30 s)
continues with growing delays: 5 s, 10, 20, 30, 60, then 120 s, up to 40 polls. After
that the order needs attention (`delivery_timeout`).

## Development and tests

No real purchases outside production. Tests mock HTTP with `respx`
(`tests/integration/test_bitrefill.py`, `tests/unit/test_bitrefill_client.py`). Read-only
calls (ping, balance, catalog) are safe against the real API with a real key.
