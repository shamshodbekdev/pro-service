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
| GET | `/v1/config` | brand, bot username, payment methods, `test_mode` |
| GET / PATCH | `/v1/me` | PATCH `{language}` |
| GET | `/v1/profile` | purchases, spent, active subscriptions, invited |
| GET | `/v1/categories` · `/v1/banners` | |
| GET | `/v1/products` | `category_id, q, service, popular, sort (position, popular, new, price_asc, price_desc), page, per_page` |
| GET | `/v1/products/{id}` · `/variants` · `/reviews` | |
| POST | `/v1/promo/quote` | `{product_id, code}` |
| POST | `/v1/orders` | `{product_id, promo_code?, auto_renew}`: reserves stock for `order_expiry_minutes` |
| GET | `/v1/orders?status=all,delivered,pending,cancelled` | paginated |
| GET | `/v1/orders/{id or BOT-id}` | |
| POST | `/v1/orders/{id}/promo` · `/pay` · `/cancel` | `{code}` · `{method}` · — |
| GET | `/v1/orders/{id}/credentials` | only for delivered orders of the caller |
| GET | `/v1/payments/demo/{external_id}` | demo checkout page data |
| POST | `/v1/payments/demo/{external_id}/confirm` · `/cancel` | **test mode only** |
| GET / PATCH | `/v1/subscriptions` · `/v1/subscriptions/{id}` | PATCH `{auto_renew}` |
| POST | `/v1/subscriptions/{id}/renew` | creates a renewal order |
| GET | `/v1/referral` | link, points, contest, leaderboard |
| GET | `/v1/reviews` · `/v1/reviews/services` · `/v1/reviews/reviewable` | |
| POST | `/v1/reviews` | `{order_id, rating 1–5, text?}`; moderated |
| GET / POST | `/v1/tickets` · `/v1/tickets/{id}/messages` · `/v1/tickets/messages` | support chat |
| POST | `/webhooks/payme` · `/webhooks/click/{step}` | Stage 2 (503 in demo) |

Rate limits (per user): 120 requests/min overall; 10/min for orders, promo and tickets;
5/min for reviews. Interactive docs are at `/api/docs` outside production.
