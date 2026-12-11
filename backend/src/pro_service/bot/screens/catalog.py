"""Catalog: categories, product lists, product card."""

from __future__ import annotations

from aiogram.types import InlineKeyboardMarkup

from pro_service.bot.callbacks import Buy, Cat, Menu, Prod, ProdAr, Rev
from pro_service.bot.ui import UI, kb
from pro_service.core.formatting import ellipsize, format_days
from pro_service.services.catalog import CategoryView, Page, ProductView

BUTTON_BUDGET = 34  # visible characters before Telegram clients start truncating


def category_list(ui: UI, cats: list[CategoryView], total: int) -> tuple[str, InlineKeyboardMarkup]:
    rows = [
        [
            ui.btn(
                f"{ui.pick(cv.category.name)} ({cv.product_count})",
                Cat(id=cv.category.id),
                custom_emoji_id=cv.category.custom_emoji_id,
                fallback_emoji=cv.category.emoji,
            )
        ]
        for cv in cats
    ]
    pairs = [rows[i][0] for i in range(len(rows))]
    grid = [pairs[i : i + 2] for i in range(0, len(pairs), 2)]
    grid.append(
        [
            ui.btn(f"{ui.t('catalog.all')} ({total})", Cat(id=0), icon="shop.all", style="primary"),
            ui.btn(ui.t("catalog.popular"), Cat(id=-1), icon="shop.sold", style="primary"),
        ]
    )
    grid.append(
        [
            ui.btn(ui.t("catalog.search"), Menu(to="search"), icon="nav.search"),
            ui.btn(ui.t("catalog.mine"), Menu(to="subs"), icon="shop.mine"),
        ]
    )
    grid.append([ui.home()])
    return ui.t("catalog.title", icon=ui.e("menu.subscriptions")), kb(grid)


def product_label(ui: UI, view: ProductView) -> str:
    """``Name · 1 oy — 75 000``: duration and price always stay visible."""
    p = view.product
    tail = f" · {ui.duration(p.duration_days)} — {ui.amount(p.price_tiyin)}"
    if not view.in_stock:
        tail += " ⛔️"
    name = ellipsize(ui.pick(p.name), max(8, BUTTON_BUDGET - len(tail)))
    return name + tail


def product_list(
    ui: UI,
    page: Page[ProductView],
    *,
    title: str,
    cat_id: int,
    back: Menu | Cat,
    page_cb: type[Cat] | None = Cat,
) -> tuple[str, InlineKeyboardMarkup]:
    rows = [
        [
            ui.btn(
                product_label(ui, v),
                Prod(id=v.product.id, cat=cat_id, page=page.page),
                custom_emoji_id=v.product.custom_emoji_id,
                fallback_emoji=v.product.emoji,
            )
        ]
        for v in page.items
    ]
    if page_cb is not None:
        rows.append(ui.pager(page.page, page.pages, lambda n: Cat(id=cat_id, page=n)))
    rows.append(ui.nav_row(back))
    text = title if page.items else f"{title}\n\n{ui.t('catalog.empty')}"
    return text, kb(rows)


def product_card(
    ui: UI, view: ProductView, *, cat: int, page: int, auto_renew: bool
) -> tuple[str, InlineKeyboardMarkup]:
    p = view.product
    icon = ui.emoji.custom_html(p.custom_emoji_id, p.emoji)
    lines = [f"{icon} <b>{ui.pick(p.name)}</b>"]
    short = ui.pick(p.short_description)
    if short:
        lines.append(f"<i>{short}</i>")
    lines.append("")
    duration = ui.duration(p.duration_days)
    days = format_days(p.duration_days, ui.lang)
    if duration != days:
        duration = f"{duration} · {days}"
    lines.append(ui.t("product.duration", icon=ui.e("shop.duration"), duration=duration))
    if p.discount_percent:
        lines.append(
            ui.t(
                "product.price_discount",
                icon=ui.e("shop.price"),
                old=ui.money(p.old_price_tiyin or 0),
                price=ui.money(p.price_tiyin),
                percent=p.discount_percent,
            )
        )
    else:
        lines.append(ui.t("product.price", icon=ui.e("shop.price"), price=ui.money(p.price_tiyin)))
    if view.unavailable:
        lines.append(ui.t("product.unavailable", icon=ui.e("status.warn")))
    elif view.on_demand:
        pass  # always available: no count to show
    elif view.in_stock:
        lines.append(ui.t("product.stock", icon=ui.e("shop.stock"), n=view.stock))
    else:
        lines.append(ui.t("product.stock_out", icon=ui.e("status.warn")))
    if p.sold_count:
        lines.append(ui.t("product.sold", icon=ui.e("shop.sold"), n=p.sold_count))
    if view.rating is not None:
        lines.append(
            ui.t("product.rating", icon=ui.e("misc.star"), rating=view.rating, n=view.reviews)
        )
    description = ui.pick(p.description)
    if description and description != short:
        details = description.removeprefix(short).strip() if short else description
        if details:
            lines += ["", details]

    rows = []
    if view.in_stock:
        rows.append(
            [
                ui.btn(
                    ui.t("product.buy", price=ui.money(p.price_tiyin)),
                    Buy(id=p.id, ar=int(auto_renew)),
                    icon="shop.buy",
                    style="success",
                )
            ]
        )
    else:
        rows.append([ui.btn(ui.t("product.out_of_stock"), Menu(to="support"), icon="menu.support")])
    if p.auto_renew_available:
        key = "product.autorenew_on" if auto_renew else "product.autorenew_off"
        rows.append(
            [
                ui.btn(
                    ui.t(key),
                    ProdAr(id=p.id, cat=cat, page=page),
                    icon="shop.autorenew",
                    style="primary" if auto_renew else None,
                )
            ]
        )
    reviews_label = (
        ui.t("product.reviews_btn", n=view.reviews)
        if view.reviews
        else ui.t("product.reviews_btn_empty")
    )
    rows.append([ui.btn(reviews_label, Rev(a="ls", svc=p.service), icon="menu.reviews")])
    back = Menu(to="catalog") if cat == -2 else Cat(id=cat, page=page)
    rows.append(ui.nav_row(back))
    return "\n".join(lines), kb(rows)
