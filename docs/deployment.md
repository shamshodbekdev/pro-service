# Deployment

> Production runs the bot in webhook mode behind OpenLiteSpeed (ADR-0014). Day-to-day
> running (jobs, backups, restore, limits, handing over to the client's bot) is in
> [operations.md](operations.md).

## Updating

```bash
cd /opt/pro-service && git pull
deploy/deploy.sh /home/<DOMAIN>/public_html <SITE_USER>
```

The script installs locked dependencies, backs up the database, runs migrations, seeds
new keys (no demo stock, admin edits kept), publishes the Mini App, restarts the API and
the bot, waits for the health check and then asks Telegram whether the webhook it has
matches `.env` (`pro-service bot-status`). It never restarts the web server or touches
other services. `deploy/smoke.sh https://<DOMAIN>` checks the public side afterwards.

## Services

| Unit | Purpose | Listens |
|---|---|---|
| `pro-service-redis` | dedicated Redis (ADR-0006) | 127.0.0.1:6382 |
| `pro-service-bot` | aiogram bot, broadcaster, scheduled jobs (ADR-0013) | 127.0.0.1:8031 (webhook mode) |
| `pro-service-api` | FastAPI | 127.0.0.1:8030 |

## Mini App and API behind OpenLiteSpeed (Phase 3)

```bash
# 1. API unit (one worker, 127.0.0.1:8030)
cp deploy/systemd/pro-service-api.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now pro-service-api

# 2. Managed vhost block: the script makes a timestamped backup next to vhost.conf first
deploy/openlitespeed/apply-vhost.sh /usr/local/lsws/conf/vhosts/<DOMAIN>/vhost.conf
/usr/local/lsws/bin/openlitespeed -t        # config test
systemctl reload lsws                       # graceful

# 3. Build and publish the SPA as the site user (backs up the docroot to /root/pro-service-backups)
make publish docroot=/home/<DOMAIN>/public_html user=<SITE_USER>

# 4. Turn on Mini App buttons and the menu button
echo 'MINIAPP_ENABLED=true' >> .env && systemctl restart pro-service-bot
```

Check: `curl https://<DOMAIN>/api/health` returns `{"status":"ok", ...}`.

## Telegram webhook (Phase 6)

Telegram posts updates to `https://<DOMAIN>/tg-<WEBHOOK_PATH_SECRET>`. The managed vhost
block proxies that path (a regex context, so the secret is not in the repository) to the
bot on 127.0.0.1:8031. The bot answers only requests that carry
`X-Telegram-Bot-Api-Secret-Token: <WEBHOOK_SECRET_TOKEN>`; others get 401, and other paths
404. Both secrets must be 16–256 characters of `A-Z a-z 0-9 _ -`, otherwise the bot
refuses to start.

```bash
# 1. Vhost block with the webhook context (backup first, then a graceful reload)
deploy/openlitespeed/apply-vhost.sh /usr/local/lsws/conf/vhosts/<DOMAIN>/vhost.conf
/usr/local/lsws/bin/openlitespeed -t && systemctl reload lsws

# 2. Switch the bot (a later line in .env overrides an earlier one)
echo 'BOT_MODE=webhook' >> .env && systemctl restart pro-service-bot

# 3. Confirm what Telegram has on record and probe the public side
runuser -u pro-service -- backend/.venv/bin/pro-service bot-status
deploy/smoke.sh https://<DOMAIN>
```

On every start the bot opens its listener first, then calls `setWebhook` (with the secret
token and the update types it handles), the menu button and the profile texts, so a new
token needs no manual steps. Stopping the bot leaves the webhook in place: Telegram keeps
updates for up to 24 hours and delivers them after the restart.

Back to polling (for example while debugging): set `BOT_MODE=polling` and restart. The
bot deletes the webhook on start.
