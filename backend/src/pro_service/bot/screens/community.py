"""Reviews, contest, rating and support screens."""

from __future__ import annotations

from html import escape
from urllib.parse import quote

from aiogram.types import InlineKeyboardMarkup

from pro_service.bot.callbacks import Menu, Rev
from pro_service.bot.ui import UI, Rows, kb
from pro_service.core.brands import service_name
from pro_service.core.formatting import stars
from pro_service.db.models import Order, Review
from pro_service.services.catalog import Page
from pro_service.services.referral import ContestView
from pro_service.services.reviews import ServiceRating

MEDALS = {1: "medal.1", 2: "medal.2", 3: "medal.3"}


def review_services(ui: UI, ratings: list[ServiceRating]) -> tuple[str, InlineKeyboardMarkup]:
    buttons = []
    for r in ratings:
        suffix = f" · ⭐ {r.rating} ({r.count})" if r.rating is not None else ""
        buttons.append(ui.btn(service_name(r.service) + suffix, Rev(a="ls", svc=r.service)))
    rows: Rows = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]
    rows.append([ui.btn(ui.t("reviews.write_btn"), Rev(a="w"), icon="misc.star", style="primary")])
    if ui.runtime.reviews_channel_url:
        rows.append(
            [
                ui.btn(
                    ui.t("reviews.channel_btn"),
                    url=ui.runtime.reviews_channel_url,
                    icon="misc.channel",
                )
            ]
        )
    rows.append([ui.home()])
    return ui.t("reviews.choose_service"), kb(rows)


def review_list(
    ui: UI, service: str, rating: ServiceRating | None, page: Page[Review]
) -> tuple[str, InlineKeyboardMarkup]:
    name = service_name(service)
    if rating and rating.rating is not None:
        lines = [ui.t("reviews.service_title", service=name, rating=rating.rating, n=rating.count)]
    else:
        lines = [ui.t("reviews.service_title_empty", service=name)]
    lines.append("")
    if not page.items:
        lines.append(ui.t("reviews.empty"))
    for review in page.items:
        text = f"{escape(review.text)}\n" if review.text else ""
        lines.append(
            ui.t(
                "reviews.item",
                stars=stars(review.rating),
                name=escape(review.user.display_name.split(" ")[0]),
                product=escape(ui.pick(review.product.name)),
                text=text,
                date=ui.date(review.created_at),
            )
        )
        lines.append("")
    rows: Rows = [ui.pager(page.page, page.pages, lambda n: Rev(a="ls", svc=service, page=n))]
    rows.append([ui.btn(ui.t("reviews.write_btn"), Rev(a="w"), icon="misc.star", style="primary")])
    rows.append(ui.nav_row(Rev(a="svc")))
    return "\n".join(lines).rstrip(), kb(rows)


def reviewable_orders(ui: UI, orders: list[Order]) -> tuple[str, InlineKeyboardMarkup]:
    if not orders:
        rows: Rows = [
            [ui.btn(ui.t("subs.buy_btn"), Menu(to="catalog"), icon="shop.buy", style="success")],
            ui.nav_row(Rev(a="svc")),
        ]
        return ui.t("reviews.no_orders"), kb(rows)
    rows = [
        [ui.btn(f"{o.public_id} · {ui.pick(o.product_name)}", Rev(a="o", order=o.id))]
        for o in orders
    ]
    rows.append(ui.nav_row(Rev(a="svc")))
    return ui.t("reviews.pick_order"), kb(rows)


def rate_prompt(ui: UI, order: Order) -> tuple[str, InlineKeyboardMarkup]:
    rows: Rows = [[ui.btn("⭐" * n, Rev(a="st", order=order.id, stars=n))] for n in range(5, 0, -1)]
    rows.append(ui.nav_row(Rev(a="svc")))
    return ui.t("reviews.rate_prompt", name=escape(ui.pick(order.product_name))), kb(rows)


def review_text_prompt(ui: UI, order_id: int, rating: int) -> tuple[str, InlineKeyboardMarkup]:
    rows: Rows = [
        [ui.btn(ui.t("common.skip"), Rev(a="sk", order=order_id, stars=rating))],
        [ui.btn(ui.t("common.cancel"), Rev(a="svc"), icon="status.fail", style="danger")],
    ]
    return ui.t("reviews.text_prompt", stars=stars(rating)), kb(rows)


def _leaderboard(ui: UI, view: ContestView) -> list[str]:
    lines = [ui.t("contest.top")]
    if not view.leaderboard:
        lines.append(ui.t("contest.top_empty"))
    for entry in view.leaderboard:
        medal = ui.e(MEDALS[entry.place]) if entry.place in MEDALS else f"{entry.place}."
        lines.append(
            ui.t("contest.top_line", medal=medal, name=escape(entry.name), points=entry.points)
        )
    return lines


def _place(ui: UI, view: ContestView) -> str:
    if view.my_place is None:
        return ui.t("contest.not_ranked")
    return ui.t("contest.your_place", place=view.my_place, points=view.my_points)


def _rules(ui: UI, view: ContestView) -> str:
    return ui.t("contest.rules", reg=view.points_registration, buy=view.points_purchase)


def _contest_header(ui: UI, view: ContestView) -> list[str]:
    c = view.contest
    if c is None:
        return [ui.t("contest.title_default")]
    lines = [ui.t("contest.title", title=escape(ui.pick(c.title)))]
    lines.append(
        ui.t(
            "contest.period",
            icon=ui.e("misc.calendar"),
            start=ui.date(c.starts_at),
            end=ui.date(c.ends_at),
        )
    )
    if ui.pick(c.description):
        lines.append(f"<i>{escape(ui.pick(c.description))}</i>")
    if c.prizes:
        lines += ["", ui.t("contest.prizes")]
        for prize in sorted(c.prizes, key=lambda p: int(p.get("place", 99))):
            place = int(prize.get("place", 0))
            medal = ui.e(MEDALS[place]) if place in MEDALS else f"{place}."
            lines.append(
                ui.t("contest.prize_line", medal=medal, title=escape(ui.pick(prize.get("title"))))
            )
    return lines


def contest(ui: UI, view: ContestView, link: str) -> tuple[str, InlineKeyboardMarkup]:
    lines = _contest_header(ui, view)
    lines += [
        "",
        ui.t("contest.link", icon=ui.e("misc.link"), link=link),
        ui.t("contest.points", points=view.my_total_points),
        ui.t("contest.invited", icon=ui.e("misc.users"), n=view.invited),
        "",
        *_leaderboard(ui, view),
        "",
        _place(ui, view),
        "",
        _rules(ui, view),
    ]
    share_text = quote(ui.t("contest.share_text", brand=ui.brand))
    share = f"https://t.me/share/url?url={quote(link)}&text={share_text}"
    rows: Rows = [
        [ui.btn(ui.t("contest.share_btn"), url=share, icon="misc.users", style="primary")],
        [ui.btn(ui.t("common.refresh"), Menu(to="contest"), icon="nav.refresh")],
        [ui.home()],
    ]
    return "\n".join(lines), kb(rows)


def rating(ui: UI, view: ContestView) -> tuple[str, InlineKeyboardMarkup]:
    lines = [
        ui.t("rating.title"),
        "",
        *_leaderboard(ui, view),
        "",
        _place(ui, view),
        "",
        _rules(ui, view),
    ]
    rows: Rows = [
        [
            ui.btn(ui.t("menu.contest"), Menu(to="contest"), icon="menu.contest", style="primary"),
            ui.btn(ui.t("common.refresh"), Menu(to="rating"), icon="nav.refresh"),
        ],
        [ui.home()],
    ]
    return "\n".join(lines), kb(rows)


def support_prompt(ui: UI) -> tuple[str, InlineKeyboardMarkup]:
    text = ui.t("support.prompt", text=escape(ui.runtime.text("support_text", ui.lang)))
    if ui.runtime.support_username:
        text += "\n\n" + ui.t(
            "support.fallback", username="@" + ui.runtime.support_username.lstrip("@")
        )
    return text, kb(
        [[ui.btn(ui.t("common.cancel"), Menu(to="home"), icon="status.fail", style="danger")]]
    )
