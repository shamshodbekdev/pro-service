# ADR-0017: Pricing engine

Status: accepted (v1.2.0)

## Context
Prices were typed by hand, and Bitrefill costs and the exchange rate kept changing.

## Decision
- The engine owns `products.price_tiyin`, and the bot and Mini App read only that column.
- Cost:
  - Bitrefill products: the documented package `price` in the account (balance) currency, from a scheduled sync and «Sync now».
  - Stock and manual products: a cost the admin types, in USD or UZS.
- Rate:
  - auto mode: Central Bank JSON (`cbu.uz`, Rate/Nominal), refreshed every `fx_refresh_hours`;
  - manual mode: the admin types the rate.
  - An optional buffer % is added: cost_uzs = cost × rate × (1 + buffer).
- Price modes:
  - `markup`: cost × (1 + markup), recalculated automatically. The markup is resolved product → category → default.
  - `manual`: the admin's price, never changed automatically.
- Rounding up to a step (100/500/1000), with an optional "nice" ending (…900).
- Floor = cost + max(min_profit_uzs, cost × min_profit %):
  - a markup price is lifted to the floor;
  - saving a manual price below the floor is refused;
  - a manual price that falls below the floor later is flagged (`unprofitable_since`) and super admins are alerted once.
- Every price change is written to `price_changes`, with who changed it, the reason, the cost and the rate.
- Before every Bitrefill purchase, a live check of availability, the cost rise against the tolerance %, and the balance. Any failure puts the order in `needs_attention`, and an admin can force the purchase.

## Consequences
Business pricing is fully managed in the admin panel (Pricing page), with no server access.
