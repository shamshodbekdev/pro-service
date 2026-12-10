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
