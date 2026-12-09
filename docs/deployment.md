# Deployment

> The complete guide lands in Phase 5/6. Until then the bot runs in polling mode as the
> `pro-service-bot` systemd unit.

## Services

| Unit | Purpose | Listens |
|---|---|---|
| `pro-service-redis` | dedicated Redis (ADR-0006) | 127.0.0.1:6382 |
| `pro-service-bot` | aiogram bot | 127.0.0.1:8031 (webhook mode) |
| `pro-service-api` | FastAPI | 127.0.0.1:8030 |
| `pro-service-worker` | scheduled jobs | none |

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
