from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, File, Query, UploadFile

from pro_service.api.deps import NotifierDep, RegisteredDep, ServicesDep, rate_limit
from pro_service.api.schemas import (
    CreateOrderIn,
    CredentialsOut,
    OrderOut,
    PageOut,
    PromoIn,
    PromoQuoteIn,
    PromoQuoteOut,
    order_out,
    page_out,
)
from pro_service.db.models import Order
from pro_service.domain.values import OrderId
from pro_service.services.checkout import ReceiptFile
from pro_service.services.promo import quote_promo
from pro_service.services.registry import Services

router = APIRouter(prefix="/v1", tags=["orders"])


async def _present(services: Services, order: Order, user_id: int, lang: str) -> OrderOut:
    async with services.container.uow() as uow:
        promo = await uow.promo.get(order.promo_code_id) if order.promo_code_id else None
        payment = await uow.payments.latest_for_order(order.id)
        receipt = await uow.receipts.latest_for_order(order.id)
    can_review = await services.reviews.can_review(user_id, order.id)
    return order_out(
        order,
        lang,
        promo_code=promo.code if promo else None,
        can_review=can_review,
        payment=payment,
        receipt=receipt,
        receipts_allowed=await services.checkout.receipts_allowed(order),
    )


@router.post("/orders", response_model=OrderOut, status_code=201)
async def create_order(
    body: CreateOrderIn, principal: RegisteredDep, services: ServicesDep
) -> OrderOut:
    await rate_limit(services, f"order:{principal.id}", limit=10, window=60)
    order = await services.checkout.create_order(
        principal.id, body.product_id, promo_code=body.promo_code, auto_renew=body.auto_renew
    )
    return await _present(services, order, principal.id, principal.lang)


@router.get("/orders", response_model=PageOut[OrderOut])
async def list_orders(
    principal: RegisteredDep,
    services: ServicesDep,
    status: Annotated[str | None, Query(pattern="^(all|delivered|pending|cancelled)$")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
) -> PageOut[OrderOut]:
    result = await services.checkout.history(principal.id, status=status, page=page, per_page=20)
    return page_out(result, [order_out(o, principal.lang) for o in result.items])


@router.get("/orders/{order_ref}", response_model=OrderOut)
async def get_order(order_ref: str, principal: RegisteredDep, services: ServicesDep) -> OrderOut:
    """``order_ref`` accepts ``123``, ``BOT-123`` or ``bot123``."""
    order = await services.checkout.get_order(OrderId.parse(order_ref).value, principal.id)
    if order.status.accepts_receipt and order.expires_at <= services.checkout.clock():
        await services.checkout.expire_due()
        order = await services.checkout.get_order(order.id, principal.id)
    return await _present(services, order, principal.id, principal.lang)


@router.post("/orders/{order_id}/promo", response_model=OrderOut)
async def apply_promo(
    order_id: int, body: PromoIn, principal: RegisteredDep, services: ServicesDep
) -> OrderOut:
    await rate_limit(services, f"promo:{principal.id}", limit=10, window=60)
    order = await services.checkout.apply_promo(order_id, principal.id, body.code)
    order = await services.checkout.get_order(order.id, principal.id)
    return await _present(services, order, principal.id, principal.lang)


@router.post("/orders/{order_id}/cancel", response_model=OrderOut)
async def cancel_order(order_id: int, principal: RegisteredDep, services: ServicesDep) -> OrderOut:
    await services.checkout.cancel_order(order_id, principal.id)
    order = await services.checkout.get_order(order_id, principal.id)
    return await _present(services, order, principal.id, principal.lang)


@router.post("/orders/{order_id}/receipt", response_model=OrderOut)
async def upload_receipt(
    order_id: int,
    file: Annotated[UploadFile, File()],
    principal: RegisteredDep,
    services: ServicesDep,
    notifier: NotifierDep,
) -> OrderOut:
    """The payment receipt (JPEG/PNG/WebP photo or PDF); admins get it in the bot at once."""
    await rate_limit(services, f"receipt:{principal.id}", limit=10, window=600)
    limit = services.receipts.max_bytes
    data = await file.read(limit + 1)
    services.receipts.check(data)  # size and real type, before anything is stored
    await services.checkout.get_order(order_id, principal.id)  # 404 for other users' orders
    path, mime = await services.receipts.save(order_id, data)
    kind = "document" if mime == "application/pdf" else "photo"
    order, receipt = await services.checkout.submit_receipt(
        order_id,
        principal.id,
        ReceiptFile(kind=kind, file_path=path, file_name=file.filename, mime_type=mime),
    )
    await notifier.on_receipt(order, receipt)
    order = await services.checkout.get_order(order_id, principal.id)
    return await _present(services, order, principal.id, principal.lang)


@router.get("/orders/{order_id}/credentials", response_model=CredentialsOut)
async def credentials(
    order_id: int, principal: RegisteredDep, services: ServicesDep
) -> CredentialsOut:
    await rate_limit(services, f"creds:{principal.id}", limit=20, window=60)
    bundle = await services.checkout.delivered(order_id, principal.id)
    return CredentialsOut(
        order_id=bundle.order.id,
        public_id=bundle.order.public_id,
        credentials=bundle.delivery.credentials,
        valid_until=bundle.subscription.expires_at if bundle.subscription else None,
    )


@router.post("/promo/quote", response_model=PromoQuoteOut)
async def promo_quote(
    body: PromoQuoteIn, principal: RegisteredDep, services: ServicesDep
) -> PromoQuoteOut:
    await rate_limit(services, f"promo:{principal.id}", limit=10, window=60)
    async with services.container.uow() as uow:
        product = await uow.products.get(body.product_id)
        if product is None or not product.is_active:
            from pro_service.core.exceptions import NotFoundError

            raise NotFoundError("product_inactive")
        quote = await quote_promo(uow, body.code, product=product, user_id=principal.id)
    return PromoQuoteOut(
        code=quote.promo.code,
        price=quote.price.tiyin,
        discount=quote.discount.tiyin,
        total=quote.total.tiyin,
    )
