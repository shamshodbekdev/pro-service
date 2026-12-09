"""Real reviews: only for delivered orders, one per order, moderated by admins."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select

from pro_service.core.exceptions import ConflictError, NotFoundError, ValidationError
from pro_service.db.base import utcnow
from pro_service.db.models import Order, Review
from pro_service.db.uow import UowFactory
from pro_service.domain.enums import OrderStatus, ReviewStatus
from pro_service.services.catalog import Page

MAX_TEXT = 1000


@dataclass(frozen=True, slots=True)
class ServiceRating:
    service: str
    rating: float | None
    count: int


class ReviewService:
    def __init__(self, uow: UowFactory) -> None:
        self._uow = uow

    async def create(self, user_id: int, order_id: int, rating: int, text: str | None) -> Review:
        if not 1 <= rating <= 5:
            raise ValidationError("invalid")
        clean = " ".join((text or "").split())[:MAX_TEXT] or None
        async with self._uow() as uow:
            order = await uow.orders.get_for_user(order_id, user_id)
            if order is None or order.status is not OrderStatus.DELIVERED:
                raise ConflictError("review_not_allowed")
            if await uow.reviews.by_order(order_id) is not None:
                raise ConflictError("review_exists")
            review = Review(
                order_id=order.id,
                user_id=user_id,
                product_id=order.product_id,
                rating=rating,
                text=clean,
                status=ReviewStatus.PENDING,
            )
            uow.reviews.add(review)
            await uow.commit()
            return review

    async def reviewable_orders(self, user_id: int, limit: int = 10) -> Sequence[Order]:
        """Delivered orders of the user that have no review yet."""
        async with self._uow() as uow:
            stmt = (
                select(Order)
                .outerjoin(Review, Review.order_id == Order.id)
                .where(
                    Order.user_id == user_id,
                    Order.status == OrderStatus.DELIVERED,
                    Review.id.is_(None),
                )
                .order_by(Order.id.desc())
                .limit(limit)
            )
            return (await uow.session.execute(stmt)).scalars().unique().all()

    async def can_review(self, user_id: int, order_id: int) -> bool:
        async with self._uow() as uow:
            order = await uow.orders.get_for_user(order_id, user_id)
            if order is None or order.status is not OrderStatus.DELIVERED:
                return False
            return await uow.reviews.by_order(order_id) is None

    async def service_ratings(self, services: Sequence[str]) -> list[ServiceRating]:
        async with self._uow() as uow:
            ratings = await uow.reviews.rating_by_service()
        return [
            ServiceRating(s, ratings[s][0] if s in ratings else None, ratings.get(s, (0, 0))[1])
            for s in services
        ]

    async def approved(
        self,
        *,
        service: str | None = None,
        product_id: int | None = None,
        page: int = 1,
        per_page: int = 5,
    ) -> Page[Review]:
        page = max(1, page)
        async with self._uow() as uow:
            items, total = await uow.reviews.approved(
                service=service, product_id=product_id, limit=per_page, offset=(page - 1) * per_page
            )
        return Page(list(items), total, page, per_page)

    async def moderate(self, review_id: int, *, approve: bool, admin_id: int) -> Review:
        async with self._uow() as uow:
            review = await uow.reviews.get(review_id, for_update=True)
            if review is None:
                raise NotFoundError()
            review.status = ReviewStatus.APPROVED if approve else ReviewStatus.REJECTED
            review.moderated_by = admin_id
            review.moderated_at = utcnow()
            uow.audit.record(
                admin_id, "review.approve" if approve else "review.reject", "review", review.id
            )
            await uow.commit()
            return review
