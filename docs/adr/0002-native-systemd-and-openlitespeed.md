# 0002. Native systemd services behind OpenLiteSpeed, no Docker

- Status: Accepted
- Date: 2026-12-10

## Context
Production is a shared server managed by CyberPanel/OpenLiteSpeed (OLS) that hosts
other sites. Ports 80/443 belong to OLS, TLS certificates are managed by CyberPanel and
installing another web server (nginx) or certbot would conflict with it. RAM is limited.

## Decision
* Run three Python processes as **systemd services** under a dedicated non-root user
  `pro-service`: `pro-service-bot`, `pro-service-api`, `pro-service-worker`
  (plus `pro-service-redis`, see ADR-0006). They listen on `127.0.0.1` only.
* OLS serves the built Mini App from the CyberPanel document root and proxies
  `/api/*` and the secret webhook path to the internal ports via `extprocessor`
  (type `proxy`) + `context` blocks in the site's vhost.
* All configuration comes from `/opt/pro-service/.env` (`EnvironmentFile=`).

## Consequences
* No container runtime overhead; logs go to journald (`journalctl -u pro-service-*`).
* Deploy is a script (`deploy/deploy.sh`), not an image build. `deploy/setup.sh` is
  idempotent so the server can be rebuilt from the repo.
* Vhost changes are versioned in `deploy/openlitespeed/` and backed up before applying.
