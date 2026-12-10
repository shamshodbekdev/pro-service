# 0014. Telegram webhook behind OpenLiteSpeed

- Status: Accepted
- Date: 2026-12-10

## Context
Phases 2–5 ran the bot with long polling. In production the bot should get updates
by webhook: Telegram retries deliveries and queues them while the bot restarts, and no
connection stays open. The server runs OpenLiteSpeed for many sites. We may not install
another web server or bind ports 80/443, and the repository is public.

## Decision
* The bot listens on 127.0.0.1:8031 (aiohttp, from aiogram). The managed vhost block
  proxies `^/tg-[A-Za-z0-9_-]+$` to it. The regex context keeps `WEBHOOK_PATH_SECRET` out
  of the repository. A plain `/tg-` context does not work because OpenLiteSpeed matches a
  context without a trailing slash exactly.
* Two secrets. A request needs the secret path **and** the
  `X-Telegram-Bot-Api-Secret-Token` header (aiogram's `SimpleRequestHandler`). Settings
  refuse to start webhook mode with placeholder or malformed secrets, or a non-HTTPS URL.
* On every start the bot opens the listener first, then calls `setWebhook` with
  `allowed_updates` taken from the routers. The menu button and profile texts are set in
  the same run. Switching to the client's bot is an `.env` change and a restart.
* Updates are handled in the background, so Telegram gets 200 at once. Polling remains
  for development (`BOT_MODE=polling`). The bot deletes the webhook when it starts in
  polling mode.
* `pro-service bot-status` shows what Telegram has on record. It masks the secret path.
  `deploy.sh` runs it after each deploy. `deploy/smoke.sh` checks the public side
  without sending anything to Telegram.

## Consequences
* The bot's `/health` is local only; OpenLiteSpeed exposes nothing but the webhook path.
* A guessed path returns 404 and a correct path without the header returns 401, so
  forged updates are refused.
* Stopping the bot keeps the webhook registered. Telegram holds updates for up to 24
  hours and delivers them after the restart.
