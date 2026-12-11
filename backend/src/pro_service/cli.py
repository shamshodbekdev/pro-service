"""Management commands: ``uv run pro-service <command>``."""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Awaitable, Callable

from sqlalchemy import select

from pro_service.core.config import get_settings
from pro_service.core.container import Container
from pro_service.core.logging import get_logger, setup_logging
from pro_service.db.models import Admin, Product, User
from pro_service.domain.enums import AdminRole
from pro_service.seed.seeder import seed

log = get_logger(__name__)


async def _with_container[T](
    fn: Callable[[Container], Awaitable[T]], *, app_name: str = "cli"
) -> T:
    container = Container.build(get_settings(), app_name=app_name)
    try:
        return await fn(container)
    finally:
        await container.close()


async def cmd_seed(c: Container, *, demo_stock: bool) -> int:
    async with c.uow() as uow:
        report = await seed(uow, c.secret_box, with_stock=demo_stock)
    print(
        f"seeded: categories+{report.categories} products+{report.products} "
        f"stock+{report.stock_added} banners+{report.banners} emoji+{report.emoji}"
    )
    return 0


async def cmd_backup(c: Container) -> int:
    from pro_service.jobs.backup import BackupError, run_backup

    try:
        target = await run_backup(c.settings)
    except BackupError as exc:
        print(f"backup failed: {exc}")
        return 1
    print(f"backup written: {target}")
    return 0


async def cmd_create_admin(c: Container, *, user_id: int, role: str) -> int:
    async with c.uow() as uow:
        if await uow.users.get(user_id) is None:
            uow.users.add(User(id=user_id, first_name=str(user_id)))
            await uow.flush()
        admin = await uow.admins.get(user_id)
        if admin is None:
            uow.admins.add(Admin(user_id=user_id, role=AdminRole(role)))
        else:
            admin.role = AdminRole(role)
        uow.audit.record(0, "admin.create", "admin", user_id, {"role": role, "via": "cli"})
        await uow.commit()
    print(f"admin {user_id} -> {role}")
    return 0


async def cmd_emoji_check(c: Container, *, send_to: list[int]) -> int:
    """Verify every custom emoji id with Telegram; optionally send a showcase message."""
    from html import escape

    from aiogram.exceptions import TelegramAPIError
    from aiogram.methods import GetCustomEmojiStickers

    from pro_service.bot.app import create_bot
    from pro_service.core.emoji import DEFAULT_EMOJI

    async with c.uow() as uow:
        entries = {e.key: e for e in await uow.emoji.all()}
        categories = list(await uow.categories.list(active_only=False))
        products = list((await uow.session.execute(select(Product))).scalars())
    ids: dict[str, tuple[str, str]] = {}
    for key, definition in DEFAULT_EMOJI.items():
        entry = entries.get(key)
        cid = (entry.custom_emoji_id if entry else None) or definition.custom_emoji_id
        if cid:
            ids[key] = (cid, entry.fallback if entry else definition.fallback)
    services: dict[str, tuple[str, str]] = {}
    for product in products:
        if product.custom_emoji_id and product.service not in services:
            services[product.service] = (product.custom_emoji_id, product.emoji)

    bot = create_bot(c.settings)
    try:
        unique = sorted({cid for cid, _ in ids.values()} | {cid for cid, _ in services.values()})
        found: set[str] = set()
        for i in range(0, len(unique), 200):
            stickers = await bot(GetCustomEmojiStickers(custom_emoji_ids=unique[i : i + 200]))
            found |= {s.custom_emoji_id for s in stickers if s.custom_emoji_id}
        missing = [k for k, (cid, _) in ids.items() if cid not in found]
        print(
            f"custom emoji: {len(unique)} ids, {len(found)} verified, missing: {missing or 'none'}"
        )

        def tg(cid: str, fallback: str) -> str:
            return f'<tg-emoji emoji-id="{escape(cid)}">{fallback}</tg-emoji>'

        groups: dict[str, list[str]] = {}
        for key, (cid, fallback) in ids.items():
            groups.setdefault(key.split(".")[0], []).append(
                f"{tg(cid, fallback)} <code>{key}</code>"
            )
        brand_lines = [
            f"{tg(cid, fb)} {escape(svc)}" for svc, (cid, fb) in sorted(services.items())
        ]
        cat_lines = [
            f"{tg(cat.custom_emoji_id, cat.emoji)} {escape(cat.slug)}"
            for cat in categories
            if cat.custom_emoji_id
        ]
        titles = {
            "menu": "Menu",
            "nav": "Navigation",
            "shop": "Shop",
            "pay": "Payment",
            "status": "Status",
            "misc": "Misc",
            "medal": "Medals",
            "admin": "Admin",
            "cat": "Category keys",
            "brand": "Brand keys",
        }
        chunks = ["<b>Pro Service · premium emoji check</b>"]
        chunks += [f"<b>{titles.get(g, g)}</b>\n" + "\n".join(lines) for g, lines in groups.items()]
        chunks.append("<b>Products (by service)</b>\n" + "\n".join(brand_lines))
        chunks.append("<b>Categories</b>\n" + "\n".join(cat_lines))
        # Telegram allows up to 100 custom emoji per message: send in parts.
        parts: list[str] = []
        current: list[str] = []
        for chunk in chunks:
            if sum(x.count("<tg-emoji") for x in current) + chunk.count("<tg-emoji") > 90:
                parts.append("\n\n".join(current))
                current = []
            current.append(chunk)
        parts.append("\n\n".join(current))
        for chat_id in send_to:
            try:
                for part in parts:
                    await bot.send_message(chat_id, part)
            except TelegramAPIError as exc:
                print(
                    f"showcase NOT sent to {chat_id}: {exc.message} (has the user started the bot?)"
                )
                continue
            print(f"showcase sent to {chat_id} ({len(parts)} messages)")
    finally:
        await bot.session.close()
    return 1 if missing else 0


async def cmd_cleanup_demo(c: Container, *, dry_run: bool) -> int:
    from pro_service.services.cleanup import cleanup_demo

    report = await cleanup_demo(c.uow, c.secret_box, dry_run=dry_run)
    print("DRY RUN: nothing was changed" if dry_run else "demo data removed:")
    for line in report.lines():
        print(f"  {line}")
    return 0


def mask_webhook_url(url: str) -> str:
    """Hide the secret part of the webhook path: ``https://host/tg-abcd…`` → ``/tg-ab***``."""
    head, sep, tail = url.partition("/tg-")
    return f"{head}{sep}{tail[:2]}***" if sep and tail else url


async def cmd_bot_status() -> int:
    """Show what Telegram has registered for this bot: identity, webhook, menu button."""
    from aiogram import Bot

    settings = get_settings()
    bot = Bot(settings.bot_token.get_secret_value())
    try:
        me = await bot.get_me()
        info = await bot.get_webhook_info()
        menu = await bot.get_chat_menu_button()
    finally:
        await bot.session.close()
    expected = settings.webhook_url if settings.bot_mode.value == "webhook" else ""
    print(f"bot:          @{me.username} (id {me.id})")
    print(f"mode:         {settings.bot_mode.value}")
    print(f"webhook:      {mask_webhook_url(info.url) or '(none: polling)'}")
    print(f"matches env:  {'yes' if info.url == expected else 'NO'}")
    print(f"pending:      {info.pending_update_count}")
    if info.last_error_message:
        print(f"last error:   {info.last_error_message} (at {info.last_error_date})")
    web_app = getattr(menu, "web_app", None)
    print(f"menu button:  {menu.type}" + (f" -> {web_app.url}" if web_app else ""))
    return 0 if info.url == expected else 1


async def cmd_humo_listener(c: Container) -> int:
    """Run the HUMO listener until SIGTERM (systemd unit pro-service-humo)."""
    import logging

    from pro_service.humo.listener import HumoListener, run_listener
    from pro_service.services.registry import Services

    setup_logging(c.settings.log_level, json=c.settings.use_json_logs)
    logging.getLogger("telethon").setLevel(logging.WARNING)
    services = Services.build(c)
    listener = HumoListener(services.humo_accounts, services.humo, c.runtime, services.humo_board)
    await run_listener(listener)
    return 0


async def humo_status_lines(c: Container) -> list[str]:
    from pro_service.humo.health import HealthBoard

    health = await HealthBoard(c.redis).read()
    lines = [f"humo:         {health.effective_state}"]
    if health.account:
        lines.append(f"humo account: {health.account}")
    if health.error:
        lines.append(f"humo error:   {health.error}")
    return lines


def main(argv: list[str] | None = None) -> int:
    settings = get_settings()
    setup_logging(settings.log_level, json=False)
    parser = argparse.ArgumentParser(prog="pro-service", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_seed = sub.add_parser("seed", help="fill the database with the starter catalog (idempotent)")
    p_seed.add_argument(
        "--demo-stock", action="store_true", help="also add fake stock items (development only)"
    )
    p_seed.add_argument("--no-stock", action="store_true", help=argparse.SUPPRESS)  # old default

    p_admin = sub.add_parser("create-admin", help="grant admin rights to a Telegram user id")
    p_admin.add_argument("user_id", type=int)
    p_admin.add_argument("--role", choices=[r.value for r in AdminRole], default=AdminRole.ADMIN)

    sub.add_parser("backup", help="dump the database now (pg_dump, with rotation)")
    sub.add_parser("bot-status", help="show the webhook and menu button Telegram has on record")
    sub.add_parser("humo-listener", help="run the HUMO payment listener (systemd service)")
    p_clean = sub.add_parser("cleanup-demo", help="remove Stage-1 demo orders and demo stock")
    p_clean.add_argument("--dry-run", action="store_true", help="only report what would go")
    p_emoji = sub.add_parser("emoji-check", help="verify custom emoji ids with Telegram")
    p_emoji.add_argument(
        "--send", type=int, action="append", default=[], help="chat id to send a showcase to"
    )

    args = parser.parse_args(argv)
    if args.command == "seed":
        return asyncio.run(_with_container(lambda c: cmd_seed(c, demo_stock=args.demo_stock)))
    if args.command == "create-admin":
        return asyncio.run(
            _with_container(lambda c: cmd_create_admin(c, user_id=args.user_id, role=args.role))
        )
    if args.command == "backup":
        return asyncio.run(_with_container(cmd_backup))
    if args.command == "cleanup-demo":
        return asyncio.run(_with_container(lambda c: cmd_cleanup_demo(c, dry_run=args.dry_run)))
    if args.command == "bot-status":
        code = asyncio.run(cmd_bot_status())
        for line in asyncio.run(_with_container(humo_status_lines)):
            print(line)
        return code
    if args.command == "humo-listener":
        return asyncio.run(_with_container(cmd_humo_listener, app_name="humo"))
    if args.command == "emoji-check":
        return asyncio.run(_with_container(lambda c: cmd_emoji_check(c, send_to=args.send)))
    parser.print_help()
    return 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
