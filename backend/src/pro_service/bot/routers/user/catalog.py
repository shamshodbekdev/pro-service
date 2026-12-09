"""Categories, product lists, search and product cards."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from pro_service.bot.callbacks import Cat, Menu, Prod, ProdAr
from pro_service.bot.navigation import present
from pro_service.bot.screens import catalog
from pro_service.bot.states import Search
from pro_service.bot.ui import UI
from pro_service.db.models import User
from pro_service.services.catalog import ProductSort
from pro_service.services.registry import Services

router = Router(name="catalog")

AR_KEY = "ps:ar:{}:{}"


@router.callback_query(Cat.filter())
async def category(
    query: CallbackQuery, callback_data: Cat, ui: UI, services: Services, user: User
) -> None:
    await query.answer()
    cat_id, page_no = callback_data.id, callback_data.page
    if cat_id > 0:
        cat = await services.catalog.category(cat_id)
        page = await services.catalog.products(category_id=cat_id, page=page_no)
        icon = ui.emoji.custom_html(cat.custom_emoji_id, cat.emoji)
        title = ui.t("catalog.category_title", icon=icon, name=ui.pick(cat.name), count=page.total)
    elif cat_id == 0:
        page = await services.catalog.products(page=page_no)
        title = ui.t("catalog.all_title", count=page.total)
    else:
        page = await services.catalog.products(
            popular_only=True, sort=ProductSort.POPULAR, page=page_no
        )
        title = ui.t("catalog.popular_title")
    screen = catalog.product_list(ui, page, title=title, cat_id=cat_id, back=Menu(to="catalog"))
    await present(query, screen, services=services, user_id=user.id)


async def _auto_renew_pref(services: Services, user_id: int, product_id: int) -> bool:
    return bool(await services.container.redis.get(AR_KEY.format(user_id, product_id)))


@router.callback_query(Prod.filter())
async def product(
    query: CallbackQuery, callback_data: Prod, ui: UI, services: Services, user: User
) -> None:
    await query.answer()
    view = await services.catalog.product(callback_data.id)
    ar = await _auto_renew_pref(services, user.id, view.product.id)
    screen = catalog.product_card(
        ui, view, cat=callback_data.cat, page=callback_data.page, auto_renew=ar
    )
    await present(query, screen, services=services, user_id=user.id)


@router.callback_query(ProdAr.filter())
async def toggle_auto_renew(
    query: CallbackQuery, callback_data: ProdAr, ui: UI, services: Services, user: User
) -> None:
    key = AR_KEY.format(user.id, callback_data.id)
    redis = services.container.redis
    enabled = not await redis.get(key)
    if enabled:
        await redis.set(key, "1", ex=7 * 86400)
    else:
        await redis.delete(key)
    await query.answer(
        ui.t("product.autorenew_info") if enabled else ui.t("subs.autorenew_disabled"),
        show_alert=enabled,
    )
    view = await services.catalog.product(callback_data.id)
    screen = catalog.product_card(
        ui, view, cat=callback_data.cat, page=callback_data.page, auto_renew=enabled
    )
    await present(query, screen, services=services, user_id=user.id)


@router.message(Search.query, F.text)
async def search(
    message: Message, ui: UI, services: Services, user: User, state: FSMContext
) -> None:
    query = (message.text or "").strip()[:64]
    page = await services.catalog.products(query=query, per_page=10)
    if page.total:
        title = ui.t("catalog.search_title", query=query, count=page.total)
    else:
        title = ui.t("catalog.search_empty", query=query)
    await state.set_state(Search.query)  # allow refining the search right away
    screen = catalog.product_list(
        ui, page, title=title, cat_id=0, back=Menu(to="catalog"), page_cb=None
    )
    await present(message, screen, services=services, user_id=user.id)
