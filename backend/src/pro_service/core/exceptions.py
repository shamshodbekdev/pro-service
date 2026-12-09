"""Domain exceptions.

Every error carries a stable ``code`` that doubles as an i18n key (``errors.<code>``),
so the bot and the Mini App render the same friendly message in the user's language.
"""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    code: str = "unexpected"
    http_status: int = 400

    def __init__(self, code: str | None = None, **params: Any) -> None:
        self.code = code or self.code
        self.params = params
        super().__init__(self.code)


class AuthError(AppError):
    code = "unauthorized"
    http_status = 401


class ForbiddenError(AppError):
    code = "forbidden"
    http_status = 403


class NotFoundError(AppError):
    code = "not_found"
    http_status = 404


class ConflictError(AppError):
    code = "conflict"
    http_status = 409


class ValidationError(AppError):
    code = "invalid"
    http_status = 422


class OutOfStockError(ConflictError):
    code = "out_of_stock"


class OrderExpiredError(ConflictError):
    code = "order_expired"


class PromoError(ValidationError):
    code = "promo_invalid"


class RateLimitedError(AppError):
    code = "rate_limited"
    http_status = 429
