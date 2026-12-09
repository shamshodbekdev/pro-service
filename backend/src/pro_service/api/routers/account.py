from __future__ import annotations

from fastapi import APIRouter, Request

from pro_service.api.deps import NotifierDep, PrincipalDep, RegisteredDep, ServicesDep, rate_limit
from pro_service.api.routers.orders import _present
from pro_service.api.schemas import (
    AutoRenewIn,
    MeIn,
    MeOut,
    OrderOut,
    ProfileOut,
    ReferralOut,
    ReviewIn,
    ReviewOut,
    SubscriptionOut,
    TicketMessageIn,
    TicketMessageOut,
    TicketOut,
    order_out,
    referral_out,
    review_out,
    subscription_out,
)
from pro_service.core.exceptions import NotFoundError
from pro_service.db.models import User
from pro_service.domain.enums import AdminRole, MediaType

router = APIRouter(prefix="/v1", tags=["account"])


def me_out(user: User, role: AdminRole | None) -> MeOut:
    return MeOut(
        id=user.id,
        first_name=user.first_name,
        full_name=user.full_name,
        username=user.username,
        phone=user.phone,
        language=user.language,
        language_selected=user.language_selected,
        registered=user.is_registered,
        registered_at=user.registered_at,
        points=user.points,
        role=role.value if role else None,
    )


@router.get("/me", response_model=MeOut)
async def me(principal: PrincipalDep) -> MeOut:
    return me_out(principal.user, principal.role)


@router.patch("/me", response_model=MeOut)
async def update_me(body: MeIn, principal: PrincipalDep, services: ServicesDep) -> MeOut:
    user = await services.accounts.set_language(principal.id, body.language)
    return me_out(user, principal.role)


@router.get("/profile", response_model=ProfileOut)
async def profile(principal: RegisteredDep, services: ServicesDep) -> ProfileOut:
    view = await services.profile.view(principal.id)
    return ProfileOut(
        me=me_out(view.user, principal.role),
        purchases=view.purchases,
        spent=view.spent_tiyin,
        active_subscriptions=view.active_subscriptions,
        invited=view.invited,
    )


@router.get("/subscriptions", response_model=list[SubscriptionOut])
async def subscriptions(principal: RegisteredDep, services: ServicesDep) -> list[SubscriptionOut]:
    return [
        subscription_out(v, principal.lang)
        for v in await services.subscriptions.active(principal.id)
    ]


@router.patch("/subscriptions/{sub_id}", response_model=list[SubscriptionOut])
async def set_auto_renew(
    sub_id: int, body: AutoRenewIn, principal: RegisteredDep, services: ServicesDep
) -> list[SubscriptionOut]:
    await services.subscriptions.set_auto_renew(sub_id, principal.id, body.auto_renew)
    return [
        subscription_out(v, principal.lang)
        for v in await services.subscriptions.active(principal.id)
    ]


@router.post("/subscriptions/{sub_id}/renew", response_model=OrderOut, status_code=201)
async def renew(sub_id: int, principal: RegisteredDep, services: ServicesDep) -> OrderOut:
    await rate_limit(services, f"order:{principal.id}", limit=10, window=60)
    order = await services.subscriptions.renew(sub_id, principal.id)
    return await _present(services, order, principal.id, principal.lang)


@router.get("/referral", response_model=ReferralOut)
async def referral(
    request: Request, principal: RegisteredDep, services: ServicesDep
) -> ReferralOut:
    view = await services.referral.view(principal.id)
    link = f"https://t.me/{request.app.state.bot_username}?start=ref_{principal.id}"
    return referral_out(view, principal.lang, link, principal.id)


@router.get("/reviews/reviewable", response_model=list[OrderOut])
async def reviewable(principal: RegisteredDep, services: ServicesDep) -> list[OrderOut]:
    return [
        order_out(o, principal.lang, can_review=True)
        for o in await services.reviews.reviewable_orders(principal.id)
    ]


@router.post("/reviews", response_model=ReviewOut, status_code=201)
async def create_review(
    body: ReviewIn, principal: RegisteredDep, services: ServicesDep, notifier: NotifierDep
) -> ReviewOut:
    await rate_limit(services, f"review:{principal.id}", limit=5, window=60)
    review = await services.reviews.create(principal.id, body.order_id, body.rating, body.text)
    order = await services.checkout.get_order(body.order_id, principal.id)
    await notifier.on_review(review, principal.user, order.product_name)
    review.user = principal.user
    review.product = order.product
    return review_out(review, principal.lang)


@router.get("/tickets", response_model=list[TicketOut])
async def tickets(principal: RegisteredDep, services: ServicesDep) -> list[TicketOut]:
    return [
        TicketOut(
            id=t.id,
            status=t.status.value,
            subject=t.subject,
            last_message_at=t.last_message_at,
            created_at=t.created_at,
        )
        for t in await services.support.user_tickets(principal.id)
    ]


@router.get("/tickets/{ticket_id}/messages", response_model=list[TicketMessageOut])
async def ticket_messages(
    ticket_id: int, principal: RegisteredDep, services: ServicesDep
) -> list[TicketMessageOut]:
    ticket = await services.support.get(ticket_id)
    if ticket.user_id != principal.id:
        raise NotFoundError()
    return [
        TicketMessageOut(
            id=m.id,
            sender=m.sender.value,
            text=m.text,
            has_media=m.media_type is not MediaType.NONE,
            created_at=m.created_at,
        )
        for m in await services.support.messages(ticket_id)
    ]


@router.post("/tickets/messages", response_model=list[TicketMessageOut], status_code=201)
async def send_message(
    body: TicketMessageIn, principal: RegisteredDep, services: ServicesDep, notifier: NotifierDep
) -> list[TicketMessageOut]:
    await rate_limit(services, f"ticket:{principal.id}", limit=10, window=60)
    post = await services.support.user_message(principal.id, body.text)
    await notifier.on_ticket(post)
    return await ticket_messages(post.ticket.id, principal, services)
