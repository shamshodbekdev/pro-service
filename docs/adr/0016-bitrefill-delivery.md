# 0016. Delivery types and Bitrefill purchases

- Status: Accepted
- Date: 2026-12-11

## Context
Not every product can be pre-loaded as encrypted stock. Gift cards and top-ups are
bought on demand from Bitrefill with a Personal API key, paid from the account balance.
Some products are fulfilled by hand. Bitrefill has no idempotency key, and a paid
purchase cannot be undone, so buying twice is the worst possible bug.

## Decision
* Each product has a `delivery_type`: `stock` (existing encrypted stock), `bitrefill` or
  `manual`. `CheckoutService` knows only the `DeliveryProvider` protocol, through a map
  from type to provider.
* Bitrefill purchases run **after** the payment commits: a post-payment hook starts
  `FulfillmentService.run_bitrefill` in the background. The order is `delivering`
  meanwhile.
* Exactly one `bitrefill_purchases` row per order, committed as `creating` before the
  request. Only requests that provably never left are retried automatically. Anything
  ambiguous becomes `uncertain` and needs an explicit admin «buy again anyway». Once an
  invoice exists, retries only poll it. Details are in
  [integrations/bitrefill.md](../integrations/bitrefill.md).
* Completion by polling: Bitrefill webhooks are not signed.
* Failures (balance too low, unavailable product, API down, timeout) set the order to
  `needs_attention`. The customer gets one calm «your order is being prepared» message.
  Admins get the facts with 🔄 Retry, Deliver by hand and Refund.
* Codes reach the customer as a **new** protected message and are kept Fernet-encrypted
  in `orders.delivery_enc` (plain text, escaped on display). The raw Bitrefill answers
  are kept encrypted in `bitrefill_purchases.raw_enc`.
* The API key lives Fernet-encrypted in the settings table and is shown masked
  (`••••abcd`). It overrides `BITREFILL_API_KEY` from `.env` and is re-read every 5 s, so
  both processes pick up a new key without a restart. Setting and removing it is
  super-admin only and audited without the key.
* The balance is cached for 5 minutes. Super admins are warned below a configurable
  threshold, at most once per 6 hours.

## Consequences
* An uncertain purchase costs an admin a look at the Bitrefill account. We accept that
  in exchange for never paying twice automatically.
* Our so'm price is set by admins. The cost in USD and an optional manual rate show the
  margin, but nothing is repriced automatically.
