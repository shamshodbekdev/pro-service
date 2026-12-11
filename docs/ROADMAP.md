# Roadmap

## Done: v1.2.0-pricing (Part A)
- The pricing engine (ADR-0017), the Bitrefill sync and the pre-purchase checks.
- The admin «Narxlar» page.
- Manual receipt payments are unchanged; `payment_mode` defaults to `manual`.

## Next: Part B, HUMO automatic payments (`humo_auto_pay`)
Branch: continue on `feat/v1.2-pricing-humo`. The code below is already merged but **inactive**: no listener service is installed, and `payment_mode=manual`.

**Already done, with tests in `tests/integration/test_humo.py` and `test_admin_humo_api.py`:**
- The library pinned in `backend/pyproject.toml` (commit 3d0bc3c).
- Migration 0004:
  - `humo_accounts`, `humo_transactions`;
  - `orders.pay_flow`, `pay_tiyin`, `auto_card_id`;
  - the unique index `uq_orders_auto_amount`;
  - `payment_cards.label`, `auto_enabled`.
- `services/checkout.py`: unique amount offsets, `flow_for_new_order`, `confirm_transfer`, the receipt fallback.
- `services/humo.py`: store, process (match or unmatched reasons), attach, dismiss, search.
- `humo/`:
  - `listener.py`: the process, with hot reload of cards and config, and catch-up;
  - `login.py`: the connect wizard and error mapping;
  - `accounts.py`: the Fernet-encrypted session;
  - `health.py`: the Redis heartbeat.
- Bot side:
  - `jobs/automation.py`: `consume_humo`, `sweep_humo`, `watch_listener`;
  - bot callbacks for the unmatched queue (`bot/routers/admin/humo.py`);
  - notifier texts.
- API `api/routers/admin_humo.py`: status, login start/code/password/cancel, restart, disconnect, check-bot, transactions plus CSV, attach/dismiss, parse.
- CLI `pro-service humo-listener`.
- Bot payment screen for auto orders (exact amount, warning, countdown).
- `/api/health` reports `humo`.

**To do, in this order:**
1. Webapp «HUMO avto to'lov» page (super admin):
   - connect wizard: api_id/api_hash/phone with a my.telegram.org link → code (warn not to forward it) → 2FA password, with a flood-wait countdown;
   - status card with Restart and Disconnect, and the bot dialog check;
   - settings: payment_mode, offset min/max, listener_down_fallback, humo_bot_username;
   - transactions with filters and CSV; the unmatched queue (attach, refunded, ignore); the parse tool.
   - Add types in `webapp/src/admin/api.ts`, plus a nav item and a route.
2. Webapp cards: an «Avto to'lov (HUMO)» toggle (`auto_enabled`). `label` is already done.
3. Webapp order page:
   - when `order.pay_flow === "auto"`, show `amount_due` with copy, the "send EXACTLY" warning and a countdown;
   - show receipt upload only when `receipts_allowed`;
   - always use `amount_due` instead of `total` for the amount to pay.
4. `deploy/systemd/pro-service-humo.service`:
   - User pro-service, `ExecStart=.venv/bin/pro-service humo-listener`, Restart=always, MemoryMax=150M;
   - install and enable it in `deploy/deploy.sh`;
   - `deploy/smoke.sh`: print the `humo` field from /api/health.
5. Docs:
   - `docs/integrations/humo-auto-pay.md` (library summary);
   - ADR-0018;
   - README Mermaid diagram of the auto flow;
   - operations.md (listener runbook);
   - CHANGELOG.
6. Release: tag v1.3.0. Then the admin connects HUMO, marks a HUMO card as auto, and sets `payment_mode=auto_receipt`. Test once with the cheapest product.
