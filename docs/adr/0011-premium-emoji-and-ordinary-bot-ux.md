# 0011. Ordinary Telegram bot behaviour, premium emoji on by default, Mini App design system

- Status: Accepted
- Date: 2026-12-10
- Supersedes: the "one live screen" part of ADR-0009; amends ADR-0004

## Context
The owner's top priority after Phase 3: the bot must behave like every normal bot.
Deleting old screens (ADR-0009) surprised users, since messages vanished from their history.
The owner has a permanent Telegram Premium subscription, so custom emoji in private
chats are allowed. The Mini App needed real brand logos, a light theme and clearer
navigation.

## Decision
**Bot messages**
* The bot never deletes messages. There is no delete code path, and the integration
  harness fails any test that calls `deleteMessage`.
* An inline button edits only the message it belongs to. Every callback is answered:
  `CallbackAnswerMiddleware` answers if the handler did not (tracked through a request
  middleware). Errors are answered by the error router with an alert.
* A reply-keyboard button sends one new message.
* Important events (order created, payment result, credentials, admin replies) are always
  new messages. On payment, the old order message loses its buttons, so no dead buttons
  remain.
* If an edit fails (message too old, or a media message), a new message is sent instead,
  once.

**Keyboards**
* The reply keyboard is plain (no `style`, no icons), persistent and resized, with a
  fixed layout in all three languages.
* Inline buttons are coloured by meaning: `success` for buy/pay/confirm/open shop/renew,
  `danger` for cancel/delete/ban, `primary` for navigation. Back and secondary buttons
  have no style.

**Premium emoji**
* `custom_emoji_enabled` now defaults to **on**. Verified ids (63, checked with
  `getCustomEmojiStickers`) ship in `core/emoji_packs.py`. Packs: RestrictedEmoji,
  tgiosicons (adaptive line icons), AppIconsPack, SocialEmoji, AiIcons, AppEmoji,
  AutodeskEmoji, ProductEmoji. Midjourney has no matching premium emoji and uses ⛵.
* The seeder adds new keys and fills only empty ids. Admin edits always win.
* Fallback (ADR-0004) is gentler now. A rejected message is re-sent without custom emoji
  right away. Only **three rejections in a row** turn the setting off, and any
  successful custom-emoji message resets the count.
* `pro-service emoji-check [--send CHAT_ID]` re-verifies every id and sends a showcase.

**Mini App**
* Design tokens (`src/index.css`) with light and dark values. The theme follows Telegram
  by default; Profile → Appearance offers System/Light/Dark. The choice is stored in
  Telegram CloudStorage (per user, across devices), with localStorage as a fallback.
* Real brand logos only, stored in `webapp/public/brands/` with sources in `SOURCES.md`.
  Simple Icons (CC0) first, then the official app icon. They are never drawn and never
  hotlinked. Logos always sit on a white tile so they read in both themes.
* lucide-react icons and no emoji as icons. Bottom tabs: Home, Catalog, Orders, Profile.
  Inner pages use the Telegram BackButton. Old `/category/:id` and `/search` links
  redirect into Catalog.
* Screenshots come from `backend/scripts/demo_api.py` (a throw-away schema and a fake
  token) plus `npm run screenshots` at 360/390/430 px in both themes.

## Consequences
Chats keep their full history, like any other bot. Custom emoji degrade per message
rather than globally on a single bad id. The Mini App has one design system that the
admin panel (Phase 4) reuses.
