# 0004. Custom (premium) emoji with automatic fallback

- Status: Accepted, amended by [ADR-0011](0011-premium-emoji-and-ordinary-bot-ux.md)
- Date: 2026-12-10

## Context
The client wants coloured buttons and premium emoji like the reference bot. We
verified against Bot API 10.5 (aiogram 3.34):

* `InlineKeyboardButton.style` / `KeyboardButton.style` (`primary`, `success`,
  `danger`) are available to **all** bots.
* `icon_custom_emoji_id` on buttons and `<tg-emoji emoji-id="…">` in messages "can only
  be used by bots that purchased additional usernames on Fragment or in the messages
  directly sent by the bot to private, group and supergroup chats if the owner of the
  bot has a Telegram Premium subscription".

We cannot know from the API whether the bot (the test bot now, `@Proserviceofbot`
later) meets that condition.

## Decision
* All emoji go through one **registry** (`core/emoji.py`, table `emoji_registry`):
  stable key → normal-emoji fallback + optional custom emoji id. Products and
  categories have their own optional `custom_emoji_id`.
* Custom emoji are rendered only when the runtime setting `custom_emoji_enabled` is on
  (off by default). Admins turn it on from the admin panel once the owner has Premium
  or a Fragment username.
* If Telegram rejects a message because of custom emoji, the bot resends it with the
  fallbacks and switches the setting off, notifying admins once.
* Button `style` is always used (no condition).

## Consequences
The bot never breaks because of emoji. Without Premium the UI still looks polished with
normal emoji and coloured buttons.
