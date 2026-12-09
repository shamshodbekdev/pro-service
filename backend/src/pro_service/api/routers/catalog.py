from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from pro_service.api.deps import PrincipalDep, ServicesDep
from pro_service.api.schemas import (
    BannerOut,
    CategoryOut,
    PageOut,
    ProductOut,
    ReviewOut,
    ServiceRatingOut,
    banner_out,
    category_out,
    page_out,
    product_out,
    review_out,
)
from pro_service.core.brands import service_name
from pro_service.services.catalog import ProductSort

router = APIRouter(prefix="/v1", tags=["catalog"])


@router.get("/categories", response_model=list[CategoryOut])
async def categories(principal: PrincipalDep, services: ServicesDep) -> list[CategoryOut]:
    return [category_out(c, principal.lang) for c in await services.catalog.categories()]


@router.get("/banners", response_model=list[BannerOut])
async def banners(principal: PrincipalDep, services: ServicesDep) -> list[BannerOut]:
    async with services.container.uow() as uow:
        rows = await uow.banners.list()
    return [banner_out(b, principal.lang) for b in rows]


@router.get("/products", response_model=PageOut[ProductOut])
async def products(
    principal: PrincipalDep,
    services: ServicesDep,
    category_id: int | None = None,
    q: Annotated[str | None, Query(max_length=64)] = None,
    sort: ProductSort = ProductSort.POSITION,
    popular: bool = False,
    service: Annotated[str | None, Query(max_length=48)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=50)] = 20,
) -> PageOut[ProductOut]:
    result = await services.catalog.products(
        category_id=category_id,
        query=q,
        sort=sort,
        popular_only=popular,
        service=service,
        page=page,
        per_page=per_page,
    )
    return page_out(result, [product_out(v, principal.lang) for v in result.items])


@router.get("/products/{product_id}", response_model=ProductOut)
async def product(product_id: int, principal: PrincipalDep, services: ServicesDep) -> ProductOut:
    return product_out(await services.catalog.product(product_id), principal.lang)


@router.get("/products/{product_id}/variants", response_model=list[ProductOut])
async def variants(
    product_id: int, principal: PrincipalDep, services: ServicesDep
) -> list[ProductOut]:
    """Other durations of the same service and plan (e.g. CapCut Pro 1 / 6 / 12 months)."""
    base = await services.catalog.product(product_id)
    page = await services.catalog.products(service=base.product.service, per_page=50)
    same = [
        v
        for v in page.items
        if v.product.service == base.product.service and v.product.name == base.product.name
    ]
    same.sort(key=lambda v: v.product.duration_days)
    return [product_out(v, principal.lang) for v in same]


@router.get("/products/{product_id}/reviews", response_model=PageOut[ReviewOut])
async def product_reviews(
    product_id: int,
    principal: PrincipalDep,
    services: ServicesDep,
    page: Annotated[int, Query(ge=1)] = 1,
) -> PageOut[ReviewOut]:
    result = await services.reviews.approved(product_id=product_id, page=page, per_page=10)
    return page_out(result, [review_out(r, principal.lang) for r in result.items])


@router.get("/reviews/services", response_model=list[ServiceRatingOut])
async def review_services(principal: PrincipalDep, services: ServicesDep) -> list[ServiceRatingOut]:
    svc = await services.catalog.services()
    ratings = await services.reviews.service_ratings([s for s, _ in svc])
    counts = dict(svc)
    return [
        ServiceRatingOut(
            service=r.service,
            name=service_name(r.service),
            rating=r.rating,
            count=r.count,
            product_count=counts.get(r.service, 0),
        )
        for r in ratings
    ]


@router.get("/reviews", response_model=PageOut[ReviewOut])
async def reviews(
    principal: PrincipalDep,
    services: ServicesDep,
    service: Annotated[str | None, Query(max_length=48)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
) -> PageOut[ReviewOut]:
    result = await services.reviews.approved(service=service, page=page, per_page=10)
    return page_out(result, [review_out(r, principal.lang) for r in result.items])
