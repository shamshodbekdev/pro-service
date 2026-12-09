# 0003. Money as integer tiyin, public order ids `BOT-<n>`

- Status: Accepted
- Date: 2026-12-10

## Context
Prices are in Uzbek so'm. Payme works in tiyin (1/100 so'm). Floating-point money
causes rounding bugs. The reference bot shows order ids like `BOT-652` and users type
them in different shapes.

## Decision
* All amounts are stored as `BIGINT` columns ending with `_tiyin` and handled in code by
  the immutable `Money` value object (integer only; constructing it from a float raises).
  Percent discounts round **down to whole so'm**.
* The public order id is the primary key formatted as `BOT-<id>`. `OrderId.parse`
  accepts `BOT-652`, `bot652`, `#652` and `652`, and rejects anything else with the
  `order_id_invalid` error code.
* Orders snapshot the product name and price at purchase time.

## Consequences
No float arithmetic anywhere in the money path; amounts map 1:1 to Payme's tiyin
fields in Stage 2. Order ids are sequential, which is acceptable because every order
lookup is scoped to its owner (or an admin).
