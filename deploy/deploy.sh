#!/usr/bin/env bash
# One-command update of a running installation (run as root from the repository).
#   deploy/deploy.sh <docroot> <site-user>
# Steps: dependencies → database backup → migrations → seed (new keys only, no demo stock)
#        → Mini App build and publish → restart API and bot → health and webhook check.
# Nothing outside this project is touched: no web server restart, no shared services.
set -euo pipefail
DOCROOT=${1:?document root required}
SITE_USER=${2:?site user required}
REPO=$(cd "$(dirname "$0")/.." && pwd)
SERVICE_USER=pro-service
HEALTH_URL=${HEALTH_URL:-http://127.0.0.1:8030/api/health}

step() { printf '\n==> %s\n' "$*"; }
as_service() { runuser -u "$SERVICE_USER" -- "$@"; }

cd "$REPO/backend"
step "dependencies"
uv sync --frozen --no-dev --inexact --quiet   # --inexact: never removes dev tools on a dev box

step "database backup before migrating"
as_service "$REPO/backend/.venv/bin/pro-service" backup

step "migrations"
"$REPO/backend/.venv/bin/alembic" upgrade head

step "seed (adds new keys only; admin edits are kept)"
"$REPO/backend/.venv/bin/pro-service" seed --no-stock

step "Mini App"
bash "$REPO/deploy/publish-webapp.sh" "$DOCROOT" "$SITE_USER"

step "restart"
systemctl restart pro-service-api pro-service-bot

step "health check"
for _ in $(seq 1 30); do
  if body=$(curl -fsS -m 5 "$HEALTH_URL" 2>/dev/null) && [[ $body == *'"status":"ok"'* ]]; then
    echo "$body"
    systemctl is-active --quiet pro-service-bot || { echo "bot is not running" >&2; exit 1; }
    step "telegram (webhook / menu button as Telegram has them)"
    for _ in $(seq 1 15); do
      if as_service "$REPO/backend/.venv/bin/pro-service" bot-status; then
        echo "deploy finished"
        exit 0
      fi
      sleep 2
    done
    echo "the webhook Telegram has does not match .env (see above)" >&2
    journalctl -u pro-service-bot -n 30 --no-pager >&2 || true
    exit 1
  fi
  sleep 2
done
echo "health check failed: $HEALTH_URL" >&2
journalctl -u pro-service-api -n 30 --no-pager >&2 || true
exit 1
