# 0010. Mini App: initData auth, server-side localization, static SPA behind OpenLiteSpeed

- Status: Accepted
- Date: 2026-12-10

## Context
The Mini App has to be fast in Telegram's in-app browser on mid-range Android phones.
It must also be impossible to impersonate another user, and it has to run on a shared
host with little RAM and no Node process to spare.

## Decision
* **Auth:** every API request carries `Authorization: tma <initData>`. The server checks
  the HMAC (`WebAppData` key), rejects data older than `INIT_DATA_TTL_SECONDS` or dated
  in the future, and takes the user id **only** from the signed payload. No sessions,
  cookies or JWTs. The precise rejection reason is logged, while clients only ever
  see `unauthorized`.
* **Registration stays in the bot** (own phone number via a contact button). Account
  pages show a one-tap "open the bot" screen, and browsing the catalog works without it.
* **Localization on the server:** catalog content and error messages come back in the
  user's language, so the client never deals with fallbacks. UI strings live in
  `webapp/src/i18n/locales/*.json`. A unit test keeps keys and placeholders identical
  across uz/ru/en.
* **Money is integer tiyin end to end**, and it is formatted on the client without floats.
* **Delivery:** `vite build` output is published to the vhost document root as the
  site user. OpenLiteSpeed serves it with an immutable cache for `/assets/` and
  `no-cache` plus a strict CSP for the shell. Framing is allowed only from Telegram
  origins. `/api/` is proxied to uvicorn on 127.0.0.1:8030 (one worker). An
  `.htaccess` rule provides the SPA fallback.
* **Demo checkout** is the `/pay/<external_id>` route of the same SPA. It shows a
  TEST MODE banner and calls `POST /api/v1/payments/demo/{id}/confirm`, which runs
  `CheckoutService.handle_payment_event`: the same path a Stage-2 provider webhook
  will use. The bot's "pay" button opens this page as a Web App.
* Telegram's BackButton mirrors in-app navigation. Haptics are used for taps,
  selections, success and error.

## Consequences
No server-side rendering and no Node at runtime. The API's RSS is about 200 MB. Stage 2 only
changes where `pay_url` points: the client opens external provider URLs with
`openLink` and keeps the in-app route for test payments.
