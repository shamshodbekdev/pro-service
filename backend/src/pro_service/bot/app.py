"""Bot application: dispatcher wiring, startup configuration, polling or webhook."""

from __future__ import annotations

import asyncio
import contextlib

from aiogram import Bot, Dispatcher, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.base import DefaultKeyBuilder
from aiogram.fsm.storage.redis import RedisStorage
from aiogram.types import (
    BotCommand,
    BotCommandScopeChat,
    BotCommandScopeDefault,
    MenuButtonCommands,
    MenuButtonWebApp,
    WebAppInfo,
)
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
from aiohttp import web

from pro_service.bot.broadcaster import Broadcaster
from pro_service.bot.middlewares.callback_answer import (
    CallbackAnswerMiddleware,
    install_answer_tracker,
)
from pro_service.bot.middlewares.context import ContextMiddleware
from pro_service.bot.middlewares.gate import GateMiddleware
from pro_service.bot.middlewares.throttling import ThrottlingMiddleware
from pro_service.bot.notifier import Notifier
from pro_service.bot.routers import errors
from pro_service.bot.routers.admin import humo as admin_humo
from pro_service.bot.routers.admin import panel as admin_panel
from pro_service.bot.routers.admin import payments as admin_payments
from pro_service.bot.routers.admin import support as admin_support
from pro_service.bot.routers.user import (
    catalog,
    fallback,
    menu,
    orders,
    reviews,
    start,
    subscriptions,
    support,
)
from pro_service.bot.ui import EmojiFallback
from pro_service.core.config import BotMode, Settings, get_settings
from pro_service.core.container import Container
from pro_service.core.logging import get_logger, setup_logging
from pro_service.domain.enums import AdminRole, Language
from pro_service.jobs import automation
from pro_service.jobs.scheduler import Scheduler
from pro_service.jobs.tasks import build_jobs
from pro_service.services.registry import Services

log = get_logger(__name__)


def create_bot(settings: Settings) -> Bot:
    bot = Bot(
        settings.bot_token.get_secret_value(),
        default=DefaultBotProperties(parse_mode=ParseMode.HTML, link_preview_is_disabled=True),
    )
    install_answer_tracker(bot)
    return bot


def build_dispatcher(
    services: Services, notifier: Notifier, *, throttle_limit: int = 5
) -> Dispatcher:
    storage = RedisStorage(
        services.container.redis,
        key_builder=DefaultKeyBuilder(prefix="ps:fsm", with_destiny=True),
        state_ttl=7 * 86400,
        data_ttl=7 * 86400,
    )
    dp = Dispatcher(storage=storage)
    context = ContextMiddleware(services, notifier)
    throttle = ThrottlingMiddleware(services.container.redis, limit=throttle_limit)
    dp.callback_query.outer_middleware(CallbackAnswerMiddleware())
    for observer in (dp.message, dp.callback_query):
        observer.outer_middleware(context)
        observer.outer_middleware(throttle)

    # Onboarding and admin replies are reachable before the gate.
    dp.include_router(errors.router)
    dp.include_router(start.router)
    dp.include_router(admin_support.router)
    dp.include_router(admin_payments.router)
    dp.include_router(admin_humo.router)
    dp.include_router(admin_panel.router)

    main = Router(name="main")
    main.message.middleware(GateMiddleware())
    main.callback_query.middleware(GateMiddleware())
    main.include_routers(
        menu.router,
        catalog.router,
        orders.router,
        subscriptions.router,
        reviews.router,
        support.router,
        fallback.router,
    )
    dp.include_router(main)
    return dp


async def configure_bot(bot: Bot, services: Services) -> None:
    """Idempotent bot profile setup, run on every start (so a new token needs no manual steps)."""
    settings = services.container.settings
    runtime = await services.container.runtime.get()
    tr = services.container.translator
    for lang in Language:
        code = None if lang is Language.UZ else lang.value
        with contextlib.suppress(Exception):
            await bot.set_my_description(
                runtime.text("bot_description", lang.value)[:512], language_code=code
            )
            await bot.set_my_short_description(
                runtime.text("bot_short_description", lang.value)[:120], language_code=code
            )
            await bot.set_my_commands(
                [
                    BotCommand(
                        command="start",
                        description=tr.t("menu.home_hint", lang.value).lstrip("🏠 "),
                    ),
                    BotCommand(command="menu", description=tr.t("menu.subscriptions", lang.value)),
                ],
                scope=BotCommandScopeDefault(),
                language_code=code,
            )
    for admin_id in await services.accounts.admin_ids(AdminRole.SUPPORT):
        with contextlib.suppress(Exception):
            await bot.set_my_commands(
                [
                    BotCommand(command="start", description="Menu"),
                    BotCommand(command="admin", description="Admin panel"),
                ],
                scope=BotCommandScopeChat(chat_id=admin_id),
            )
    if settings.miniapp_enabled and settings.public_base_url.startswith("https"):
        button = MenuButtonWebApp(
            text=runtime.brand_name[:16] or "Shop", web_app=WebAppInfo(url=settings.webapp_url)
        )
        await bot.set_chat_menu_button(menu_button=button)
    else:
        await bot.set_chat_menu_button(menu_button=MenuButtonCommands())


def install_emoji_fallback(services: Services, notifier: Notifier) -> None:
    async def disable() -> None:
        runtime = await services.container.runtime.get()
        if runtime.custom_emoji_enabled:
            await services.container.runtime.update({"custom_emoji_enabled": False}, admin_id=0)
            services.emoji.invalidate()
            await notifier.on_error(
                RuntimeError("custom emoji rejected by Telegram; fallback enabled"), "emoji"
            )

    EmojiFallback.callback = disable


async def main() -> None:
    settings = get_settings()
    setup_logging(settings.log_level, json=settings.use_json_logs)
    container = Container.build(settings, app_name="bot")
    services = Services.build(container)
    bot = create_bot(settings)
    notifier = Notifier(bot, services)
    # The customer hears «payment confirmed» before any delivery step reports back.
    services.checkout.post_payment_hooks.insert(0, notifier.on_payment)
    services.fulfillment.listeners.append(notifier)
    install_emoji_fallback(services, notifier)
    dp = build_dispatcher(services, notifier)
    me = await bot.me()
    log.info("bot.starting", username=me.username, mode=settings.bot_mode.value)
    await configure_bot(bot, services)
    broadcaster = asyncio.create_task(Broadcaster(bot, services, notifier).run_forever())
    humo_consumer = asyncio.create_task(automation.consume_humo(services, notifier))
    scheduler = asyncio.create_task(
        Scheduler(
            container.redis, build_jobs(services, notifier), on_error=notifier.on_error
        ).run_forever()
    )
    try:
        if settings.bot_mode is BotMode.WEBHOOK:
            await _run_webhook(bot, dp, settings)
        else:
            await bot.delete_webhook(drop_pending_updates=False)
            await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        for task in (broadcaster, scheduler, humo_consumer):
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(services.fulfillment.wait_idle(), 15)
        await bot.session.close()
        await container.close()


def build_webhook_app(bot: Bot, dp: Dispatcher, settings: Settings) -> web.Application:
    """aiohttp app that receives Telegram updates on the secret path (plus a local /health).

    Requests without the right ``X-Telegram-Bot-Api-Secret-Token`` header are refused, so
    knowing the path alone is not enough to inject updates.
    """
    app = web.Application(client_max_size=2 * 1024 * 1024)
    SimpleRequestHandler(
        dispatcher=dp, bot=bot, secret_token=settings.webhook_secret_token.get_secret_value()
    ).register(app, path=settings.webhook_path)

    async def health(_: web.Request) -> web.Response:
        return web.json_response({"status": "ok", "mode": "webhook"})

    app.router.add_get("/health", health)
    setup_application(app, dp, bot=bot)
    return app


async def _run_webhook(bot: Bot, dp: Dispatcher, settings: Settings) -> None:
    app = build_webhook_app(bot, dp, settings)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, settings.bot_host, settings.bot_port)
    await site.start()
    log.info("bot.webhook_listening", host=settings.bot_host, port=settings.bot_port)
    # Register only once the listener is up, so Telegram's first delivery is not refused.
    await bot.set_webhook(
        settings.webhook_url,
        secret_token=settings.webhook_secret_token.get_secret_value(),
        allowed_updates=dp.resolve_used_update_types(),
        drop_pending_updates=False,
        max_connections=20,
    )
    info = await bot.get_webhook_info()
    log.info(
        "bot.webhook_set",
        pending=info.pending_update_count,
        last_error=info.last_error_message,
    )
    try:
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()


def run() -> None:
    asyncio.run(main())
