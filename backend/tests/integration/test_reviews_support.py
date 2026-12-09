import pytest

from pro_service.core.exceptions import ConflictError, NotFoundError, ValidationError
from pro_service.domain.enums import MediaType, PaymentMethod, ReviewStatus, TicketStatus

from .conftest import World

pytestmark = pytest.mark.integration


async def _delivered_order(world: World, uid: int) -> int:
    product = await world.product()
    order = await world.checkout.create_order(uid, product.id)
    payment = await world.checkout.start_payment(order.id, uid, PaymentMethod.PAYME)
    await world.checkout.demo_confirm(payment.external_id, uid)
    return order.id


async def test_reviews_only_for_delivered_orders_and_moderated(world: World) -> None:
    await world.user(1)
    product = await world.product()
    pending = await world.checkout.create_order(1, product.id)
    with pytest.raises(ConflictError, match="review_not_allowed"):
        await world.reviews.create(1, pending.id, 5, "x")
    order_id = await _delivered_order(world, 1)
    assert [o.id for o in await world.reviews.reviewable_orders(1)] == [order_id]
    with pytest.raises(ValidationError):
        await world.reviews.create(1, order_id, 6, None)
    review = await world.reviews.create(1, order_id, 4, "  Juda   yaxshi  ")
    assert review.text == "Juda yaxshi" and review.status is ReviewStatus.PENDING
    with pytest.raises(ConflictError, match="review_exists"):
        await world.reviews.create(1, order_id, 5, None)
    assert not await world.reviews.can_review(1, order_id)
    assert await world.reviews.reviewable_orders(1) == []

    # Not visible before moderation.
    assert (await world.reviews.approved(service="canva")).total == 0
    await world.reviews.moderate(review.id, approve=True, admin_id=99)
    page = await world.reviews.approved(service="canva")
    assert page.total == 1 and page.items[0].rating == 4
    ratings = await world.reviews.service_ratings(["canva", "figma"])
    assert (ratings[0].rating, ratings[0].count) == (4.0, 1)
    assert (ratings[1].rating, ratings[1].count) == (None, 0)
    rejected = await world.reviews.moderate(review.id, approve=False, admin_id=99)
    assert rejected.status is ReviewStatus.REJECTED
    with pytest.raises(NotFoundError):
        await world.reviews.moderate(424242, approve=True, admin_id=99)


async def test_support_ticket_lifecycle(world: World) -> None:
    await world.user(1)
    with pytest.raises(ValidationError):
        await world.support.user_message(1, "   ")
    first = await world.support.user_message(1, "Salom")
    assert first.created and first.ticket.status is TicketStatus.OPEN
    second = await world.support.user_message(
        1, None, media_type=MediaType.PHOTO, media_file_id="F"
    )
    assert not second.created and second.ticket.id == first.ticket.id

    reply = await world.support.admin_reply(first.ticket.id, 77, "Javob")
    assert reply.ticket.status is TicketStatus.ANSWERED
    assert reply.ticket.assigned_admin_id == 77
    messages = await world.support.messages(first.ticket.id)
    assert [m.sender.value for m in messages] == ["user", "user", "admin"]

    closed = await world.support.close(first.ticket.id, by_admin=77)
    assert closed.status is TicketStatus.CLOSED
    third = await world.support.user_message(1, "Yana savol")
    assert third.created and third.ticket.id != first.ticket.id
    assert len(await world.support.user_tickets(1)) == 2
    assert (await world.support.get(third.ticket.id)).user_id == 1
    with pytest.raises(NotFoundError):
        await world.support.admin_reply(999999, 77, "x")
    with pytest.raises(ValidationError):
        await world.support.admin_reply(third.ticket.id, 77, "")


async def test_accounts_roles_and_language(world: World) -> None:
    await world.user(5, registered=False)
    user = await world.accounts.set_language(5, "ru-RU")
    assert user.language == "ru" and user.language_selected
    assert await world.accounts.admin_role(1352529899) is not None
    assert await world.accounts.admin_role(5) is None
    assert 1352529899 in await world.accounts.admin_ids()
    from pro_service.services.accounts import normalize_phone, parse_referrer

    assert normalize_phone("+998 (90) 123-45-67") == "+998901234567"
    with pytest.raises(ValidationError):
        normalize_phone("123")
    assert parse_referrer("ref_12") == 12
    assert parse_referrer("ref_x") is None
    assert parse_referrer("product_3") is None
