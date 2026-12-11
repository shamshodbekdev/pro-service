# 0015. Manual card-transfer payments confirmed by an admin

- Status: Accepted
- Date: 2026-12-11

## Context
The shop goes live before Payme/Click merchant accounts exist. Customers in Uzbekistan
commonly pay small shops by transferring to a HUMO/UZCARD card and sending a screenshot.
Stage 1's demo payment page had to disappear completely. The paid-order flow
(delivery, subscription, referral points, stats) must stay the same, so that Payme/Click
can plug in later.

## Decision
* `PAYMENT_MODE=manual` is the production mode (the default). `live` stays refused while
  Payme/Click are stubs. There is no demo mode any more.
* Statuses: `awaiting_payment → pending_review → paid → delivering → delivered`, plus
  `rejected`, `expired`, `cancelled`, `needs_attention` and `refunded`.
* Creating an order picks one active card: the primary card, or the least recently used
  one with rotation on. A snapshot of the card is stored on the order, so editing a card
  never changes what a customer was told. No active card means no orders
  (`payments_unavailable`).
* The receipt is a photo or PDF, from the bot or the Mini App. It is type-checked by its
  magic bytes, at most 10 MB, and stored with mode 0600 in `RECEIPT_DIR`. That folder is
  separate from the public `MEDIA_DIR` and served only to admins. The bot also keeps
  Telegram's `file_id`. Every admin with role `admin` or higher gets it at
  once with ✅ Approve / ❌ Reject.
* **First admin wins.** Approve and reject lock the order row (`SELECT … FOR UPDATE`) and
  act only on `pending_review` with a pending receipt. Everyone else gets
  `handled=False` and the name of the admin who decided. Every admin's copy of the
  receipt message is edited to show the decision. Nothing is deleted.
* Approval writes a `Payment(provider="manual", external_id="receipt-<id>")` and runs the
  existing paid flow. Rejection stores the reason and gives the customer a fresh payment
  window to send a correct receipt or cancel.
* An order under review never expires and cannot be cancelled by the customer: the money
  may already be on the card.
* Receipts waiting longer than `receipt_reminder_minutes` are re-announced to admins
  once (`remind_receipts`).
* Cards and payment settings are super-admin only. Lists show masked numbers. The full
  number is sent only to the edit form.

## Consequences
* An admin must be reachable during working hours. The reminder job and the menu badge
  make waiting receipts hard to miss.
* A receipt is evidence, not proof. Admins check the bank app before approving. Wrong
  approvals are corrected with a refund, which is recorded and audited.
* Payme/Click later call the same `_mark_paid` path from their webhook handlers.
