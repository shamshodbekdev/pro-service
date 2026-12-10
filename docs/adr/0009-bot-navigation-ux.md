# 0009. Bot navigation: edit in place, one live screen, events as new messages

- Status: Partly superseded by [ADR-0011](0011-premium-emoji-and-ordinary-bot-ux.md):
  the bot no longer deletes messages or tracks one live screen
- Date: 2026-12-10

## Context
The reference bot sends a new message for every tap and floods the chat. Some of its
screens do something other than what their button says, and labels get cut off so
prices disappear.

## Decision
* **Inline navigation edits the current message** (`bot/ui.py: show`). If a message
  can't be edited (too old, or it's a media message), it is replaced: deleted, then sent again.
* **Reply-keyboard taps** necessarily produce a new message. The previous navigation
  screen (tracked per user in Redis) is deleted, so the chat holds **one live screen**.
* **Events are new messages and are never edited away:** delivered credentials
  (sent with `protect_content`), admin replies, referral notices, reminders.
* When a payment is confirmed (from the bot, the Mini App or a webhook), the order
  screen in the chat turns into a "paid" banner. Its message id is stored on the order.
* Every main-menu entry maps to exactly one screen builder (`bot/navigation.py`).
  The end-to-end test asserts this in all three languages.
* Product buttons are rendered as `Name · duration — price` with the *name*
  ellipsized to a fixed budget, so the duration and price are always visible.
  One product per row, with pagination.
* Handlers stay thin: screens are pure functions `(UI, data) → (text, keyboard)`,
  and business rules live in `services/`.

## Consequences
The chat stays clean, and every screen can be tested without Telegram. The flow tests
feed real updates through the dispatcher with a recording session that also validates
Telegram HTML and the 64-byte callback-data limit.
