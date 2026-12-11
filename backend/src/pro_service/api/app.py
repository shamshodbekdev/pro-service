"""FastAPI application factory (Mini App API, admin API, provider webhooks)."""

from __future__ import annotations

import asyncio
import contextlib
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import structlog
from aiogram import Bot
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles

from pro_service import __version__
from pro_service.api.errors import install_error_handlers
from pro_service.api.routers import (
    account,
    admin,
    admin_humo,
    admin_pricing,
    catalog,
    orders,
    public,
    webhooks,
)
from pro_service.bot.app import create_bot, install_emoji_fallback
from pro_service.bot.notifier import Notifier
from pro_service.core.config import Settings, get_settings
from pro_service.core.container import Container
from pro_service.core.logging import get_logger, setup_logging
from pro_service.services.registry import Services

log = get_logger(__name__)


def create_app(
    settings: Settings | None = None, *, services: Services | None = None, bot: Bot | None = None
) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        own = services is None
        svc = services or Services.build(Container.build(settings, app_name="api"))
        tg = bot or create_bot(settings)
        notifier = Notifier(tg, svc)
        svc.checkout.post_payment_hooks.insert(0, notifier.on_payment)
        svc.fulfillment.listeners.append(notifier)
        install_emoji_fallback(svc, notifier)
        app.state.services = svc
        app.state.notifier = notifier
        try:
            app.state.bot_username = (await tg.me()).username or ""
        except Exception:  # pragma: no cover - offline start
            app.state.bot_username = ""
        log.info("api.started", version=__version__)
        try:
            yield
        finally:
            # Let a Bitrefill purchase that is under way store its answer.
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(svc.fulfillment.wait_idle(), 15)
            if bot is None:
                await tg.session.close()
            if own:
                await svc.container.close()

    app = FastAPI(
        title="Pro Service API",
        version=__version__,
        lifespan=lifespan,
        docs_url=None if settings.is_production else "/api/docs",
        redoc_url=None,
        openapi_url=None if settings.is_production else "/api/openapi.json",
    )
    install_error_handlers(app)
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        structlog.contextvars.bind_contextvars(request_id=request_id)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            structlog.contextvars.unbind_contextvars("request_id")
        elapsed = round((time.perf_counter() - started) * 1000, 1)
        response.headers["x-request-id"] = request_id
        response.headers["cache-control"] = response.headers.get("cache-control", "no-store")
        response.headers["x-content-type-options"] = "nosniff"
        response.headers["referrer-policy"] = "no-referrer"
        if request.url.path != "/api/health":
            log.info(
                "api.request",
                method=request.method,
                path=request.url.path,
                status=response.status_code,
                ms=elapsed,
                user_id=getattr(request.state, "user_id", None),
            )
        return response

    app.include_router(public.router, prefix="/api")
    app.include_router(catalog.router, prefix="/api")
    app.include_router(orders.router, prefix="/api")
    app.include_router(account.router, prefix="/api")
    app.include_router(admin.router, prefix="/api")
    app.include_router(admin_pricing.router, prefix="/api")
    app.include_router(admin_humo.router, prefix="/api")
    app.include_router(webhooks.router, prefix="/api")
    with contextlib.suppress(OSError):
        settings.media_dir.mkdir(parents=True, exist_ok=True)
    if settings.media_dir.is_dir():
        app.mount("/api/media", StaticFiles(directory=settings.media_dir), name="media")
    return app


def run() -> None:  # pragma: no cover - process entry point
    import uvicorn

    settings = get_settings()
    setup_logging(settings.log_level, json=settings.use_json_logs)
    uvicorn.run(
        "pro_service.api.app:create_app",
        factory=True,
        host=settings.api_host,
        port=settings.api_port,
        workers=1,
        proxy_headers=True,
        forwarded_allow_ips="127.0.0.1",
        log_config=None,
        access_log=False,
    )
