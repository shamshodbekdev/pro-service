from __future__ import annotations

import contextlib

from fastapi import APIRouter, Request
from sqlalchemy import text

from pro_service import __version__
from pro_service.api.deps import ServicesDep
from pro_service.api.schemas import ConfigOut, HealthOut
from pro_service.domain.enums import Language

router = APIRouter(tags=["public"])


@router.get("/health", response_model=HealthOut)
async def health(services: ServicesDep) -> HealthOut:
    db_ok = redis_ok = False
    with contextlib.suppress(Exception):  # failures are reported in the payload
        async with services.container.uow() as uow:
            await uow.session.execute(text("SELECT 1"))
        db_ok = True
    humo = "unknown"
    with contextlib.suppress(Exception):
        redis_ok = bool(await services.container.redis.ping())
        humo = (await services.humo_board.read()).effective_state
    return HealthOut(
        status="ok" if db_ok and redis_ok else "degraded",
        database=db_ok,
        redis=redis_ok,
        version=__version__,
        humo=humo,
    )


@router.get("/v1/config", response_model=ConfigOut)
async def config(request: Request, services: ServicesDep) -> ConfigOut:
    runtime = await services.container.runtime.get()
    lang = Language.parse(request.headers.get("accept-language"))
    return ConfigOut(
        brand=runtime.brand_name,
        bot_username=request.app.state.bot_username,
        languages=[lang.value for lang in Language],
        default_language=services.container.settings.default_language,
        payment_instructions=runtime.text("payment_instructions", lang.value),
        receipt_max_bytes=services.container.settings.receipt_max_bytes,
        order_expiry_minutes=runtime.order_expiry_minutes,
        reviews_channel_url=runtime.reviews_channel_url,
        support_username=runtime.support_username.lstrip("@"),
    )
