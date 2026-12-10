"""FastAPI dependencies: services, authenticated user, admin role, rate limits."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header, Request

from pro_service.bot.notifier import Notifier
from pro_service.core.exceptions import AuthError, ForbiddenError, RateLimitedError
from pro_service.core.logging import get_logger
from pro_service.core.security import InitData, validate_init_data
from pro_service.db.models import User
from pro_service.domain.enums import AdminRole, Language
from pro_service.services.accounts import TelegramProfile
from pro_service.services.registry import Services

log = get_logger(__name__)


def get_services(request: Request) -> Services:
    return request.app.state.services  # type: ignore[no-any-return]


def get_notifier(request: Request) -> Notifier:
    return request.app.state.notifier  # type: ignore[no-any-return]


ServicesDep = Annotated[Services, Depends(get_services)]
NotifierDep = Annotated[Notifier, Depends(get_notifier)]


@dataclass(frozen=True, slots=True)
class Principal:
    user: User
    init_data: InitData
    role: AdminRole | None

    @property
    def id(self) -> int:
        return self.user.id

    @property
    def lang(self) -> str:
        return (
            self.user.language
            if self.user.language_selected
            else Language.parse(self.init_data.user.language_code).value
        )


async def rate_limit(services: Services, key: str, *, limit: int, window: int) -> None:
    redis = services.container.redis
    full = f"ps:rl:{key}:{window}"
    count = await redis.incr(full)
    if count == 1:
        await redis.expire(full, window)
    if count > limit:
        raise RateLimitedError()


LOOPBACK = {"127.0.0.1", "::1"}


def client_ip(request: Request) -> str:
    """The caller's address. ``X-Forwarded-For`` is trusted only from the local reverse
    proxy (OpenLiteSpeed on the same host); anyone else could forge it."""
    host = request.client.host if request.client else "-"
    forwarded = request.headers.get("x-forwarded-for")
    if host in LOOPBACK and forwarded:
        return forwarded.split(",")[0].strip() or host
    return host


async def get_principal(
    request: Request,
    services: ServicesDep,
    authorization: Annotated[str | None, Header()] = None,
) -> Principal:
    """Every request is authenticated with Telegram ``initData`` (never trust client ids)."""
    settings = services.container.settings
    if not authorization or not authorization.lower().startswith("tma "):
        raise AuthError("unauthorized")
    try:
        data = validate_init_data(
            authorization[4:].strip(),
            settings.bot_token.get_secret_value(),
            max_age_seconds=settings.init_data_ttl_seconds,
        )
    except AuthError as exc:  # the precise reason is for logs only
        log.info("api.auth_rejected", reason=exc.code)
        # Forged or replayed initData: slow down guessing from one address.
        await rate_limit(services, f"authfail:{client_ip(request)}", limit=30, window=60)
        raise AuthError("unauthorized") from None
    await rate_limit(services, f"u:{data.user.id}", limit=120, window=60)
    user = await services.accounts.get(data.user.id)
    redis = services.container.redis
    if user is None or await redis.set(f"ps:seen:api:{data.user.id}", "1", ex=600, nx=True):
        user = await services.accounts.touch(
            TelegramProfile(
                id=data.user.id,
                first_name=data.user.first_name,
                last_name=data.user.last_name,
                username=data.user.username,
                language_code=data.user.language_code,
            ),
            start_payload=data.start_param,
        )
    if user.is_banned:
        raise ForbiddenError("banned")
    role = await services.accounts.admin_role(user.id)
    request.state.user_id = user.id
    return Principal(user=user, init_data=data, role=role)


PrincipalDep = Annotated[Principal, Depends(get_principal)]


async def get_registered(principal: PrincipalDep) -> Principal:
    if not principal.user.is_registered:
        raise ForbiddenError("not_registered")
    return principal


RegisteredDep = Annotated[Principal, Depends(get_registered)]


def require_role(minimum: AdminRole):  # type: ignore[no-untyped-def]
    async def dependency(principal: PrincipalDep) -> Principal:
        if principal.role is None or principal.role.rank < minimum.rank:
            raise ForbiddenError("forbidden")
        return principal

    return dependency


AdminDep = Annotated[Principal, Depends(require_role(AdminRole.ADMIN))]
SupportDep = Annotated[Principal, Depends(require_role(AdminRole.SUPPORT))]
SuperAdminDep = Annotated[Principal, Depends(require_role(AdminRole.SUPER_ADMIN))]
