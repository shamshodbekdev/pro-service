from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from pro_service.api.deps import NotifierDep, RegisteredDep, ServicesDep, rate_limit
from pro_service.api.schemas import (
    CreateOrderIn,
    CredentialsOut,
    DemoPaymentOut,
    OrderOut,
    PageOut,
    PayIn,
    PromoIn,
    PromoQuoteIn,
    PromoQuoteOut,
    order_out,
    page_out,
    payment_out,
)
from pro_service.db.models import Order
from pro_service.domain.values import OrderId
from pro_service.services.promo import quote_promo
from pro_service.services.registry import Services

router = APIRouter(prefix="/v1", tags=["orders"])


async def _present(services: Services, order: Order, user_id: int, lang: str) -> OrderOut:
    async with services.container.uow() as uow:
        promo = await uow.promo.get(order.promo_code_id) if order.promo_code_id else None
        payment = await uow.payments.latest_for_order(order.id)
    can_review = await services.reviews.can_review(user_id, order.id)
    return order_out(
        order,
        lang,
        promo_code=promo.code if promo else None,
        can_review=can_review,
        payment=payment,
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
    if order.status.value == "pending" and order.expires_at <= services.checkout.clock():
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


@router.post("/orders/{order_id}/pay", response_model=OrderOut)
async def pay(
    order_id: int, body: PayIn, principal: RegisteredDep, services: ServicesDep
) -> OrderOut:
    await services.checkout.start_payment(order_id, principal.id, body.method)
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
        test_mode=bundle.delivery.test_mode,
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


# ------------------------------------------------------------------ demo payment page


@router.get("/payments/demo/{external_id}", response_model=DemoPaymentOut)
async def demo_payment(
    external_id: str, principal: RegisteredDep, services: ServicesDep
) -> DemoPaymentOut:
    payment, order = await services.checkout.payment_for_user(external_id, principal.id)
    return DemoPaymentOut(
        payment=payment_out(payment),
        order=await _present(services, order, principal.id, principal.lang),
    )


@router.post("/payments/demo/{external_id}/confirm", response_model=OrderOut)
async def demo_confirm(
    external_id: str, principal: RegisteredDep, services: ServicesDep, notifier: NotifierDep
) -> OrderOut:
    """TEST MODE: runs exactly the flow a real provider webhook triggers."""
    outcome = await services.checkout.demo_confirm(external_id, principal.id)
    order = await services.checkout.get_order(outcome.order.id, principal.id)
    return await _present(services, order, principal.id, principal.lang)


@router.post("/payments/demo/{external_id}/cancel", response_model=OrderOut)
async def demo_cancel(
    external_id: str, principal: RegisteredDep, services: ServicesDep
) -> OrderOut:
    order = await services.checkout.demo_cancel(external_id, principal.id)
    order = await services.checkout.get_order(order.id, principal.id)
    return await _present(services, order, principal.id, principal.lang)
