# HTTP API

Base path: `/api`. JSON only. Money values are integers in **tiyin** (1 so'm = 100 tiyin).

## Authentication

```
Authorization: tma <Telegram.WebApp.initData>
Accept-Language: uz | ru | en        # language for error messages
```

`initData` is validated with HMAC-SHA256 (key `WebAppData` + bot token). It expires after
`INIT_DATA_TTL_SECONDS` (default 24 h). Account endpoints also require the user to have
registered in the bot (`403 not_registered` otherwise).

## Errors

```json
{ "error": { "code": "out_of_stock", "message": "Afsuski, bu mahsulot tugagan" } }
```

| Status | Typical codes |
|---|---|
| 401 | `unauthorized` |
| 403 | `forbidden`, `banned`, `not_registered` |
| 404 | `not_found`, `order_not_found`, `product_inactive` |
| 409 | `out_of_stock`, `order_not_pending`, `review_exists` |
| 410 | `order_expired` |
| 422 | `invalid` (with `fields`), `promo_invalid`, `promo_expired`, … |
| 429 | `rate_limited` |

## Endpoints

| Method | Path | Notes |
|---|---|---|
| GET | `/health` | no auth; DB and Redis status |
| GET | `/v1/config` | brand, bot username, payment instructions, receipt size limit, order window |
| GET / PATCH | `/v1/me` | PATCH `{language}` |
| GET | `/v1/profile` | purchases, spent, active subscriptions, invited |
| GET | `/v1/categories` · `/v1/banners` | |
| GET | `/v1/products` | `category_id, q, service, popular, sort (position, popular, new, price_asc, price_desc), page, per_page` |
| GET | `/v1/products/{id}` · `/variants` · `/reviews` | |
| POST | `/v1/promo/quote` | `{product_id, code}` |
| POST | `/v1/orders` | `{product_id, promo_code?, auto_renew}`: `awaiting_payment` with the card to pay to; reserves stock for `order_expiry_minutes` |
| GET | `/v1/orders?status=all,delivered,pending,cancelled` | paginated |
| GET | `/v1/orders/{id or BOT-id}` | |
| POST | `/v1/orders/{id}/promo` · `/cancel` | `{code}` · — (not while the receipt is under review) |
| POST | `/v1/orders/{id}/receipt` | multipart `file`: JPEG/PNG/WebP/PDF ≤ 10 MB → `pending_review`, admins notified |
| GET | `/v1/orders/{id}/credentials` | only for delivered orders of the caller |
| GET / PATCH | `/v1/subscriptions` · `/v1/subscriptions/{id}` | PATCH `{auto_renew}` |
| POST | `/v1/subscriptions/{id}/renew` | creates a renewal order |
| GET | `/v1/referral` | link, points, contest, leaderboard |
| GET | `/v1/reviews` · `/v1/reviews/services` · `/v1/reviews/reviewable` | |
| POST | `/v1/reviews` | `{order_id, rating 1–5, text?}`; moderated |
| GET / POST | `/v1/tickets` · `/v1/tickets/{id}/messages` · `/v1/tickets/messages` | support chat |
| POST | `/webhooks/payme` · `/webhooks/click/{step}` | Stage 2 (503 until then) |

Rate limits (per user): 120 requests/min overall; 10/min for orders, promo and tickets;
5/min for reviews. Interactive docs are at `/api/docs` outside production.

## Admin API

All under `/api/v1/admin`, same `tma` authentication. The minimum role is in brackets
(`S` support, `A` admin, `SA` super admin). Every change is written to the audit log.

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/dashboard` | S | KPIs, 14-day revenue series, top products, low stock, counters, Bitrefill balance |
| GET | `/counters` | S | Menu badges: receipts to review, needs attention, manual delivery, open tickets |
| GET | `/payments?status=pending,approved,rejected,history&q=&page=` | A | Receipt queue (oldest first) and history |
| GET | `/receipts/{id}/file` | A | The receipt file (`Cache-Control: no-store`) |
| POST | `/orders/{id}/approve` | A | Approve the receipt; `handled=false` + `reviewer_name` if someone was first |
| POST | `/orders/{id}/reject` | A | `{reason}` (sent to the customer) |
| GET | `/orders?status=&q=&user_id=&page=` | S | Orders (q: `BOT-123`, user id, @username, name) |
| GET | `/orders/{id}` | S | Order with payments, receipts and the Bitrefill purchase |
| POST | `/orders/{id}/cancel` | A | Cancel an unpaid order (releases stock) |
| POST | `/orders/{id}/retry` | A | `{force}`: automatic delivery again; never buys twice (`purchase_uncertain` → explicit force) |
| POST | `/orders/{id}/refund` | A | Record a refund (money returned outside the bot); cancels the subscription |
| POST | `/orders/{id}/deliver` | A | Manual delivery of a paid / needs-attention order (`credentials`) |
| PUT | `/orders/{id}/note` | S | Admin note |
| GET/PATCH | `/products`, `/products/{id}` | S/A | List, edit (price in tiyin, flags, texts, `delivery_type`, Bitrefill link) |
| POST | `/products` | A | Create a product |
| POST | `/products/{id}/stock` | A | Add stock lines (encrypted, duplicates skipped) |
| GET/PATCH | `/categories`, `/categories/{id}` | S/A | List, show/hide, rename |
| GET | `/users?q=&banned=&page=`, `/users/{id}` | S | Users, user detail with stats |
| POST | `/users/{id}/ban`, `/users/{id}/points` | A | Ban/unban, adjust points |
| GET/PUT | `/admins` | SA | List, set role (`admin`/`support`/`null`) |
| GET/POST/PUT | `/promos`, `/promos/{id}` | A | Promo codes |
| GET/POST/PUT/DELETE | `/banners`, `/banners/{id}` | A | Home banners |
| GET | `/reviews?status=` | S | Reviews |
| POST | `/reviews/{id}/moderate` | A | Approve/reject |
| GET | `/tickets?status=`, `/tickets/{id}/messages` | S | Support tickets |
| POST | `/tickets/{id}/reply`, `/tickets/{id}/close` | S | Reply (sent by the bot), close |
| GET | `/broadcasts`, `/broadcasts/audience?audience=&language=` | A | History, audience size |
| POST | `/broadcasts`, `/broadcasts/{id}/cancel` | A | Queue (HTML text, up to 3 https buttons), stop |
| GET/PATCH | `/settings` | A | Allow-listed runtime settings; payment settings need SA |
| GET/POST/PUT/DELETE | `/cards`, `/cards/{id}`, `/cards/{id}/number` | SA | Payment cards (masked in lists) |
| GET | `/bitrefill` | A | Key source (`db`/`env`/`none`), masked key, balance |
| PUT/DELETE | `/bitrefill/key` | SA | Set (`{key}`, stored encrypted) / remove the panel key |
| POST | `/bitrefill/test` | SA | Ping + balance with the current key |
| GET | `/bitrefill/products?q=&country=`, `/bitrefill/products/{id}` | A | Catalog search for product linking |
| GET/PATCH | `/emoji`, `/emoji/{key}` | A | Emoji registry (custom emoji id, fallback) |
| GET | `/audit?page=` | SA | Audit log |
