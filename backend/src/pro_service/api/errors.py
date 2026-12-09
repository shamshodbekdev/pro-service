"""Uniform JSON errors: ``{"error": {"code": ..., "message": <localized>}}``."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from pro_service.core.exceptions import AppError
from pro_service.core.i18n import get_translator
from pro_service.core.logging import get_logger
from pro_service.domain.enums import Language

log = get_logger(__name__)


def _lang(request: Request) -> str:
    return Language.parse(request.headers.get("accept-language", "")).value


def _body(request: Request, code: str, **params: object) -> dict[str, object]:
    tr = get_translator()
    key = f"errors.{code}"
    message = (
        tr.t(key, _lang(request), **params)
        if tr.has(key)
        else tr.t("errors.unexpected", _lang(request))
    )
    return {"error": {"code": code, "message": message}}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(_body(request, exc.code, **exc.params), status_code=exc.http_status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        body = _body(request, "invalid")
        body["error"]["fields"] = [  # type: ignore[index]
            {"loc": list(e.get("loc", [])), "type": e.get("type")} for e in exc.errors()
        ]
        return JSONResponse(body, status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "invalid", 401: "unauthorized", 403: "forbidden"}.get(
            exc.status_code, "unexpected"
        )
        return JSONResponse(_body(request, code), status_code=exc.status_code)

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception) -> JSONResponse:
        log.error("api.unhandled_error", path=request.url.path, exc_info=exc)
        notifier = getattr(request.app.state, "notifier", None)
        if notifier is not None:
            await notifier.on_error(exc, f"API {request.method} {request.url.path}")
        return JSONResponse(_body(request, "unexpected"), status_code=500)
