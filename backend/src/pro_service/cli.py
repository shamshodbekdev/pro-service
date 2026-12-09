"""Management commands: ``uv run pro-service <command>``."""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Awaitable, Callable

from pro_service.core.config import get_settings
from pro_service.core.container import Container
from pro_service.core.logging import get_logger, setup_logging
from pro_service.db.models import Admin, User
from pro_service.domain.enums import AdminRole
from pro_service.seed.seeder import seed

log = get_logger(__name__)


async def _with_container(fn: Callable[[Container], Awaitable[int]]) -> int:
    container = Container.build(get_settings(), app_name="cli")
    try:
        return await fn(container)
    finally:
        await container.close()


async def cmd_seed(c: Container, *, no_stock: bool) -> int:
    async with c.uow() as uow:
        report = await seed(uow, c.secret_box, with_stock=not no_stock)
    print(
        f"seeded: categories+{report.categories} products+{report.products} "
        f"stock+{report.stock_added} banners+{report.banners} emoji+{report.emoji}"
    )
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


def main(argv: list[str] | None = None) -> int:
    settings = get_settings()
    setup_logging(settings.log_level, json=False)
    parser = argparse.ArgumentParser(prog="pro-service", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_seed = sub.add_parser("seed", help="fill the database with the demo catalog (idempotent)")
    p_seed.add_argument("--no-stock", action="store_true", help="do not add demo stock items")

    p_admin = sub.add_parser("create-admin", help="grant admin rights to a Telegram user id")
    p_admin.add_argument("user_id", type=int)
    p_admin.add_argument("--role", choices=[r.value for r in AdminRole], default=AdminRole.ADMIN)

    args = parser.parse_args(argv)
    if args.command == "seed":
        return asyncio.run(_with_container(lambda c: cmd_seed(c, no_stock=args.no_stock)))
    if args.command == "create-admin":
        return asyncio.run(
            _with_container(lambda c: cmd_create_admin(c, user_id=args.user_id, role=args.role))
        )
    parser.print_help()
    return 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
