# Operations

Day-to-day running of a Pro Service installation. Deployment itself is in
[deployment.md](deployment.md).

## Services

| Unit | Purpose | Memory cap |
|---|---|---|
| `pro-service-api` | FastAPI, one uvicorn worker on 127.0.0.1:8030 | systemd `MemoryMax` |
| `pro-service-bot` | aiogram bot, broadcaster and scheduled jobs | 300 MB |
| `pro-service-redis` | dedicated Redis on 127.0.0.1:6382 | 64 MB |

```bash
systemctl status pro-service-api pro-service-bot pro-service-redis
journalctl -u pro-service-bot -f            # structured logs (JSON in production)
journalctl -u pro-service-bot | grep job.    # scheduled job runs and failures
curl -s http://127.0.0.1:8030/api/health     # {"status":"ok","database":true,"redis":true,...}
```

## Scheduled jobs (ADR-0013)

| Job | When | What |
|---|---|---|
| `expire_orders` | every minute | unpaid (or rejected) orders after the payment window → expired, stock released, buttons → «Choose again». Orders under review never expire |
| `remind_receipts` | every minute | a receipt waiting longer than *receipt reminder* minutes is re-sent to admins, once |
| `poll_bitrefill` | every 30 s | Bitrefill purchases still in progress: check, deliver the code or raise attention |
| `recover_bitrefill` | every 5 min | a purchase stuck in «creating» for 10 min (crash mid-call) → uncertain, admins alerted |
| `check_bitrefill_balance` | every 30 min | balance below the threshold → super admins warned (at most every 6 h) |
| `expire_subscriptions` | every 5 min | ended subscriptions → expired, user gets «Renew now» |
| `remind_subscriptions` | every 15 min | 3 days and 1 day before the end, once each |
| `backup` | daily 03:30 Tashkent | `pg_dump` to `BACKUP_DIR`, rotation by `BACKUP_KEEP_DAYS` |

A failure is logged as `job.failed` and reported to super admins (at most once a minute).

## Backups

```bash
runuser -u pro-service -- /opt/pro-service/backend/.venv/bin/pro-service backup   # now
ls -l /var/lib/pro-service/backups/
```

Restore into a fresh database (never over a live one without a fresh backup first):

```bash
systemctl stop pro-service-bot pro-service-api
createdb -h 127.0.0.1 -U <db-user> <new-db>
pg_restore -h 127.0.0.1 -U <db-user> -d <new-db> --no-owner /var/lib/pro-service/backups/<file>.dump
# point DATABASE_URL in .env at <new-db>, then:
systemctl start pro-service-api pro-service-bot
```

Copy the backup directory off the server regularly; a backup on the same disk does not
survive losing the disk.

## Going live: payments and delivery

### Payment cards (super admin)

Admin panel → **Settings → Payment cards → Add card**: number, holder name as on the
card, type (HUMO/UZCARD/VISA…), bank, *Primary*. Lists show only the last four digits.
Without an active card customers cannot order ("payments temporarily unavailable").
With several cards either the primary one is shown, or, with *Rotate cards* on, the
least recently used. Each order keeps the card it showed, so editing or disabling a card
never changes what a customer was told. Disable a card rather than delete it while orders
that show it are still open.

*Payment settings* in the same page: payment window (default 30 min), receipt
reminder interval, the instruction text in uz/ru/en, the Bitrefill low-balance
threshold and the USD rate used only for the margin estimate.

### Reviewing receipts (admin)

Every admin gets the receipt in the bot with ✅ Approve / ❌ Reject. The same queue is
in the panel → **Payments**; the menu badge shows how many wait. Check the money in the
bank app **before** approving. The first decision wins: other admins' copies change to
«Approved — name», and a late click only shows who decided. Reject asks for a reason
(quick picks or your own text). The customer gets it in their language and can send a
new receipt or cancel.

### Bitrefill key (super admin)

Panel → **Settings → Bitrefill → Set key**: paste the Personal API key (Bitrefill →
Settings → Personal API). It is stored Fernet-encrypted, shown only as `••••abcd`, and
works at once in the API and the bot, with no restart. **Test connection** does a ping
and a balance check (read-only). **Replace key** overwrites it. **Remove** falls back to
`BITREFILL_API_KEY` from `.env`, if set. Setting and removing are in the audit log,
without the key. The balance shows on the dashboard and turns red below the threshold.

### Linking products and delivery types (admin)

Panel → **Products → product → Delivery type**:

* **Stock**: credentials from the encrypted stock you upload (as before).
* **Bitrefill**: search the catalog (name, optionally a two-letter country), pick the
  product and the package or denomination. The card shows Bitrefill's cost, our price in
  so'm and, if a USD rate is set, the margin. Our price is never changed automatically.
  Save. A Bitrefill product without a link cannot be saved.
* **Manual**: after approval admins get «Manual delivery needed» with a *Deliver*
  button; type the credentials in the bot or in the panel (order → Deliver).

Products with Bitrefill or manual delivery are always shown as available.

### Orders that need attention

Delivery that could not finish sets the order to **needs attention**. The customer gets
one calm «your order is being prepared» message; admins get the reason and
🔄 *Retry*, *Deliver*, *Refund*:

| Reason | What to do |
|---|---|
| Bitrefill balance too low | top up on Bitrefill, then *Retry* (the failed attempt bought nothing) |
| product unavailable on Bitrefill | *Deliver* by hand, or link another package and *Retry* |
| Bitrefill not answering / rate limit | wait a few minutes, *Retry* |
| purchase state unknown | **check the Bitrefill account first** (Orders/Invoices). If the purchase exists, copy the code and *Deliver*; if not, *Retry* → «Buy again anyway» |
| Bitrefill taking too long | the invoice exists: *Retry* only checks it again, never buys twice |
| out of stock | upload stock, then *Retry* |
| no key / not linked | set the key or link the product, then *Retry* |

*Refund* only records that the money went back (send it from the bank app yourself). It
cancels the subscription and is audited. An order still delivering cannot be refunded.

### Removing Stage-1 demo data

`pro-service cleanup-demo --dry-run` reports what would go; without `--dry-run` it
removes, in one transaction, orders paid by the demo provider (with their payments,
subscriptions, reviews, promo uses and referral points), seeded demo stock and the old
test-mode emoji. Users, admins, the catalog, settings and real orders stay. Back up first.

## Common tasks

| Task | Command |
|---|---|
| Update to the latest `main` | `git pull && deploy/deploy.sh <docroot> <site-user>` |
| Grant an admin role | Admin panel → Users → user → Role (super admins only), or `pro-service create-admin` |
| Check premium emoji | `pro-service emoji-check --send <telegram-id>` |
| What Telegram has registered (webhook, queue, last error, menu button) | `pro-service bot-status` |
| Public smoke test | `deploy/smoke.sh https://<DOMAIN>` |
| Live Payme/Click | Stage 2: placeholders, so `PAYMENT_MODE=live` is refused at start; card transfer (`manual`) is the production mode |
| Remove demo data | `pro-service cleanup-demo --dry-run`, then without `--dry-run` (after a backup) |

## Handing over to the client's bot

Everything that depends on the bot is configured from `.env` on start. To move the shop
to another bot:

1. Create the bot with @BotFather. Do not set a webhook or menu button there; the bot
   does both.
2. In `.env`, change `BOT_TOKEN`, and `SUPER_ADMIN_IDS` if the owners change. Keep
   `WEBHOOK_PATH_SECRET` and `WEBHOOK_SECRET_TOKEN`, or generate new ones with
   `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`.
3. `systemctl restart pro-service-bot pro-service-api`. The API restart matters: it
   checks Mini App `initData` with the token.
4. `pro-service bot-status` must show the new bot, `matches env: yes`, and the
   `web_app` menu button.
5. In @BotFather, optionally set the bot picture, and the Mini App domain under
   *Bot Settings → Configure Mini App* if you want a direct `t.me/<bot>/app` link.

Users, orders and subscriptions stay in the database. Users of the old bot must open the
new one and press Start before it can message them.


## Limits and protection

* Bot: per-user throttling in Redis. Users who block the bot are marked and skipped by
  broadcasts.
* API:
  * Authentication uses Telegram `initData` only (HMAC, 24 h max age).
  * 120 requests/min per user, with stricter limits on orders, promo codes, credentials,
    reviews and tickets.
  * 30 failed logins/min per IP address. `X-Forwarded-For` is trusted only from the local
    proxy.
* Errors: users get a friendly message, and super admins get a rate-limited report with
  the context.
