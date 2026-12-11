"""Payment provider callbacks: Stage 2.

The handlers exist so the URLs can be registered with the providers ahead of time.
Until then they answer 503: payments are manual card transfers (ADR-0015).
Stage 2 implements the Payme Merchant API (JSON-RPC) and Click SHOP API
(prepare/complete), verifies signatures and marks the order paid
through the same internal flow as an approved receipt, idempotent per provider
transaction id.
"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

router = APIRouter(prefix="/webhooks", tags=["webhooks"], include_in_schema=False)


@router.post("/payme")
async def payme() -> JSONResponse:  # TODO(stage-2): Payme Merchant API
    return JSONResponse({"error": {"code": "not_enabled"}}, status_code=503)


@router.post("/click/{step}")
async def click(step: str) -> JSONResponse:  # TODO(stage-2): Click prepare/complete
    return JSONResponse({"error": {"code": "not_enabled"}}, status_code=503)
