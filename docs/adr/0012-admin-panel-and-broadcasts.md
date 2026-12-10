# 0012. Admin panel in the Mini App, audited admin API, broadcasts in the bot process

- Status: Accepted
- Date: 2026-12-10

## Context
Phase 4 adds the back office: statistics, order handling (including manual delivery
when stock runs out), catalog and stock, users, promo codes, banners, review and ticket
moderation, broadcasts and runtime settings. Admins work from their phones in Telegram,
and the server has little RAM.

## Decision
* **One SPA.** The admin panel lives under `/admin` in the same Mini App bundle and uses
  the same design system (tokens, light/dark, components). Phones get a drawer menu and
  wide screens a fixed sidebar. Telegram BackButton and browser history work like in the
  shop.
* **Roles.** Roles are ranked `support < admin < super_admin` and enforced in the API
  (`SupportDep`, `AdminDep`, `SuperAdminDep`). The UI only hides what a role can't use.
  Super admins come from `SUPER_ADMIN_IDS` and can't be demoted or banned from the panel.
* **Audit.** Every change goes through `AdminService` and writes an `audit_log` row in the
  same transaction.
* **Settings allow-list.** The panel edits only an explicit set of runtime settings.
  Payment mode, tokens and secrets stay in `.env`.
* **Manual delivery** stores the typed credentials encrypted as a sold stock item. That
  gives the order the same "show credentials" path as automatic delivery. The user gets
  them as a new, protected message.
* **Refunds** in stage 1 are recorded, not executed: money goes back outside the bot, and
  the order, payment and subscription change state.
* **Broadcasts** are queued by the API and sent by a `Broadcaster` task in the bot
  process. There is no extra process (RAM), and the bot already owns the Telegram rate
  limits. It sends ~20 messages/s, honours `RetryAfter`, and saves a `last_user_id`
  cursor after each batch of 100, so a restart resumes without duplicates. Users who
  blocked the bot are marked and skipped from then on. Cancelling stops at the next
  batch. The broadcaster can move to the Phase 5 worker unchanged.
* `/admin` in the bot shows a live summary with buttons into the panel.

## Consequences
Admins get a full back office inside Telegram with no extra deployment. Every action is
traceable. A broadcast to many users takes minutes, not seconds, which is intended.
