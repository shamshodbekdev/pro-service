import pytest
from sqlalchemy import func, select

from pro_service.core.security import SecretBox
from pro_service.db.models import Product, StockItem
from pro_service.db.uow import UowFactory
from pro_service.seed.data import PRODUCTS
from pro_service.seed.seeder import seed

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("clean_db")]


async def test_seed_is_idempotent(uow_factory: UowFactory, secret_box: SecretBox) -> None:
    async with uow_factory() as uow:
        first = await seed(uow, secret_box)
    async with uow_factory() as uow:
        second = await seed(uow, secret_box)
    assert first.products == len(PRODUCTS)
    assert first.categories == 6
    assert second.products == second.categories == second.stock_added == 0

    async with uow_factory() as uow:
        counts = await uow.categories.product_counts()
        cats = {c.slug: counts[c.id] for c in await uow.categories.list()}
        expected = {"design": 6, "video": 3, "movies": 2, "ai": 12, "education": 3, "security": 5}
        assert cats == expected
        stock_q = select(func.count()).select_from(StockItem)
        stock = (await uow.session.execute(stock_q)).scalar_one()
        assert stock == sum(p.stock for p in PRODUCTS)
        item = (await uow.session.execute(select(StockItem).limit(1))).scalar_one()
        assert "proservice.test" in secret_box.decrypt(item.payload_enc)
        canva_q = select(Product).where(Product.slug == "canva-edu-pro-1y")
        canva = (await uow.session.execute(canva_q)).scalar_one()
        assert canva.price_tiyin == 100_000_00
        assert canva.discount_percent == 33


async def test_seed_fills_emoji_ids_without_overwriting_admin_edits(
    uow_factory: UowFactory, secret_box: SecretBox
) -> None:
    from pro_service.core.emoji_packs import PACK_IDS
    from pro_service.db.models import Category, EmojiEntry

    async with uow_factory() as uow:
        await seed(uow, secret_box, with_stock=False)
    async with uow_factory() as uow:
        s = uow.session
        wave = (
            await s.execute(select(EmojiEntry).where(EmojiEntry.key == "misc.wave"))
        ).scalar_one()
        assert wave.custom_emoji_id == PACK_IDS["misc.wave"]
        ai = (await s.execute(select(Category).where(Category.slug == "ai"))).scalar_one()
        assert ai.custom_emoji_id == PACK_IDS["cat.ai"]
        canva = (
            await s.execute(select(Product).where(Product.slug == "canva-edu-pro-1y"))
        ).scalar_one()
        assert canva.custom_emoji_id == PACK_IDS["brand.canva"]
        # Admin edits: a custom id and a cleared entry.
        wave.custom_emoji_id = "111"
        ai.custom_emoji_id = "222"
        await uow.commit()
    async with uow_factory() as uow:
        await seed(uow, secret_box, with_stock=False)
    async with uow_factory() as uow:
        s = uow.session
        wave = (
            await s.execute(select(EmojiEntry).where(EmojiEntry.key == "misc.wave"))
        ).scalar_one()
        ai = (await s.execute(select(Category).where(Category.slug == "ai"))).scalar_one()
        assert (wave.custom_emoji_id, ai.custom_emoji_id) == ("111", "222")


async def test_seed_moves_superseded_defaults_but_keeps_admin_edits(
    uow_factory: UowFactory, secret_box: SecretBox
) -> None:
    from pro_service.core.emoji import DEFAULT_EMOJI
    from pro_service.core.emoji_packs import SUPERSEDED
    from pro_service.db.models import EmojiEntry

    async with uow_factory() as uow:
        await seed(uow, secret_box, with_stock=False)
    async with uow_factory() as uow:
        rows = {e.key: e for e in (await uow.session.execute(select(EmojiEntry))).scalars()}
        # As an earlier release seeded it, and one entry an admin changed.
        old_id, old_fallback = SUPERSEDED["shop.mine"]
        rows["shop.mine"].custom_emoji_id, rows["shop.mine"].fallback = old_id, old_fallback
        rows["nav.home"].custom_emoji_id = "999"
        await uow.commit()
    async with uow_factory() as uow:
        await seed(uow, secret_box, with_stock=False)
    async with uow_factory() as uow:
        rows = {e.key: e for e in (await uow.session.execute(select(EmojiEntry))).scalars()}
        mine = DEFAULT_EMOJI["shop.mine"]
        assert (rows["shop.mine"].custom_emoji_id, rows["shop.mine"].fallback) == (
            mine.custom_emoji_id,
            mine.fallback,
        )
        assert rows["nav.home"].custom_emoji_id == "999"


def test_registry_has_no_unintended_duplicate_emoji() -> None:
    """Different meanings get different images (a few deliberate pairs share one)."""
    from collections import defaultdict

    from pro_service.core.emoji import DEFAULT_EMOJI

    by_id: dict[str, set[str]] = defaultdict(set)
    for key, d in DEFAULT_EMOJI.items():
        if d.custom_emoji_id:
            by_id[d.custom_emoji_id].add(key)
    shared = {frozenset(keys) for keys in by_id.values() if len(keys) > 1}
    allowed = {
        frozenset({"menu.expiry", "status.wait"}),
        frozenset({"menu.reviews", "misc.star"}),
        frozenset({"shop.duration", "misc.calendar"}),
    }
    assert shared <= allowed, shared - allowed
