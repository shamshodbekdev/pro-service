"""Idempotent seeding: running it twice yields the same database state."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func, select

from pro_service.core.emoji import DEFAULT_EMOJI
from pro_service.core.emoji_packs import PACK_IDS, SUPERSEDED
from pro_service.core.security import SecretBox
from pro_service.db.base import utcnow
from pro_service.db.models import (
    Banner,
    Category,
    Contest,
    EmojiEntry,
    Product,
    PromoCode,
    StockItem,
)
from pro_service.db.uow import UnitOfWork
from pro_service.domain.enums import ContestStatus, PromoKind, StockStatus
from pro_service.domain.values import TIYIN_PER_SUM
from pro_service.seed.data import BANNERS, CATEGORIES, PRODUCTS, SERVICES, t


@dataclass
class SeedReport:
    categories: int = 0
    products: int = 0
    stock_added: int = 0
    banners: int = 0
    emoji: int = 0


def demo_credential(product_slug: str, n: int) -> str:
    digest = hashlib.sha256(f"{product_slug}:{n}".encode()).hexdigest().upper()
    code = f"DEMO-{digest[:4]}-{digest[4:8]}"
    login = f"demo-{product_slug.split('-')[0]}-{n:03d}@proservice.test"
    return f"Login: {login}\nPassword: {code}"


async def seed(uow: UnitOfWork, box: SecretBox, *, with_stock: bool = True) -> SeedReport:
    report = SeedReport()
    s = uow.session

    # --- emoji registry
    # New keys are added; verified custom ids fill only empty slots (admin edits win).
    existing_emoji = {e.key: e for e in (await s.execute(select(EmojiEntry))).scalars()}
    for key, definition in DEFAULT_EMOJI.items():
        entry = existing_emoji.get(key)
        if entry is None:
            s.add(
                EmojiEntry(
                    key=key,
                    fallback=definition.fallback,
                    description=definition.description,
                    custom_emoji_id=definition.custom_emoji_id,
                )
            )
            report.emoji += 1
        elif entry.custom_emoji_id is None and definition.custom_emoji_id:
            entry.custom_emoji_id = definition.custom_emoji_id
        elif key in SUPERSEDED and entry.custom_emoji_id == SUPERSEDED[key][0]:
            # Still the old default (not an admin edit): move to the new default.
            entry.custom_emoji_id = definition.custom_emoji_id
            if entry.fallback == SUPERSEDED[key][1]:
                entry.fallback = definition.fallback

    # --- categories
    categories: dict[str, Category] = {}
    for position, cat in enumerate(CATEGORIES):
        category = await uow.categories.get_by_slug(cat.slug)
        if category is None:
            category = Category(slug=cat.slug, name=cat.name, emoji=cat.emoji, position=position)
            s.add(category)
            report.categories += 1
        if category.custom_emoji_id is None:
            category.custom_emoji_id = PACK_IDS.get(f"cat.{cat.slug}")
        categories[cat.slug] = category
    await s.flush()

    # --- products
    products: dict[str, Product] = {}
    for position, p in enumerate(PRODUCTS):
        service = SERVICES[p.service]
        row = await uow.products.get_by_slug(p.slug)
        if row is None:
            row = Product(
                slug=p.slug,
                category_id=categories[p.category].id,
                service=p.service,
                name=p.name,
                short_description=service.about,
                description={
                    lang: f"{service.about[lang]}\n\n{service.features[lang]}"
                    for lang in service.about
                },
                emoji=service.emoji,
                duration_days=p.days,
                price_tiyin=p.price * TIYIN_PER_SUM,
                old_price_tiyin=p.old_price * TIYIN_PER_SUM if p.old_price else None,
                tags=list(p.tags),
                is_popular=p.popular,
                position=position,
            )
            s.add(row)
            report.products += 1
        if row.custom_emoji_id is None:
            row.custom_emoji_id = PACK_IDS.get(f"brand.{row.service}")
        products[p.slug] = row
    await s.flush()

    # --- demo stock (top up to the seeded amount, never duplicates)
    if with_stock:
        counts = await uow.products.stock_counts()
        for p in PRODUCTS:
            product = products[p.slug]
            have = counts.get(product.id, 0)
            total = (
                await s.execute(
                    select(func.count())
                    .select_from(StockItem)
                    .where(StockItem.product_id == product.id)
                )
            ).scalar_one()
            for n in range(int(total) + 1, int(total) + 1 + max(0, p.stock - have)):
                payload = demo_credential(p.slug, n)
                s.add(
                    StockItem(
                        product_id=product.id,
                        payload_enc=box.encrypt(payload),
                        payload_hash=hashlib.sha256(payload.encode()).hexdigest(),
                        status=StockStatus.AVAILABLE,
                    )
                )
                report.stock_added += 1

    # --- banners
    if not (await s.execute(select(func.count()).select_from(Banner))).scalar_one():
        for position, b in enumerate(BANNERS):
            product_slug = b.get("product")
            s.add(
                Banner(
                    title=b["title"],
                    subtitle=b["subtitle"],
                    gradient=b["gradient"],
                    product_id=products[str(product_slug)].id if product_slug else None,
                    link=b.get("link"),
                    position=position,
                )
            )
            report.banners += 1

    # --- a welcome promo code and an active contest
    if not (await s.execute(select(PromoCode).where(PromoCode.code == "WELCOME10"))).first():
        s.add(PromoCode(code="WELCOME10", kind=PromoKind.PERCENT, value=10, per_user_limit=1))
    if not (await s.execute(select(func.count()).select_from(Contest))).scalar_one():
        now = utcnow()
        s.add(
            Contest(
                title=t("Dekabr konkursi", "Декабрьский конкурс", "December contest"),
                description=t(
                    "Eng ko'p ball to'plagan 3 ishtirokchi sovg'a oladi!",
                    "Три участника с наибольшим количеством баллов получат призы!",
                    "The top 3 participants by points win prizes!",
                ),
                prizes=[
                    {
                        "place": 1,
                        "title": t(
                            "ChatGPT Plus 1 oy", "ChatGPT Plus 1 мес", "ChatGPT Plus 1 month"
                        ),
                    },
                    {
                        "place": 2,
                        "title": t("CapCut Pro 1 oy", "CapCut Pro 1 мес", "CapCut Pro 1 month"),
                    },
                    {
                        "place": 3,
                        "title": t("Canva Pro 1 oy", "Canva Pro 1 мес", "Canva Pro 1 month"),
                    },
                ],
                starts_at=now - timedelta(days=1),
                ends_at=now + timedelta(days=30),
                status=ContestStatus.ACTIVE,
            )
        )

    await uow.commit()
    return report
