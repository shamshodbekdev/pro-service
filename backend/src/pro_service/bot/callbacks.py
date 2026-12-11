"""Typed callback data. Prefixes are short: Telegram limits callback data to 64 bytes."""

from __future__ import annotations

from aiogram.filters.callback_data import CallbackData


class Menu(CallbackData, prefix="m"):
    to: str  # home|catalog|history|profile|subs|reviews|contest|rating|support|lang|chk|search|find


class Cat(CallbackData, prefix="c"):
    id: int  # >0 category, 0 = all products, -1 = popular
    page: int = 1


class Prod(CallbackData, prefix="p"):
    id: int
    cat: int = 0
    page: int = 1


class ProdAr(CallbackData, prefix="pa"):
    id: int
    cat: int = 0
    page: int = 1


class Buy(CallbackData, prefix="b"):
    id: int
    ar: int = 0


class Ord(CallbackData, prefix="o"):
    id: int
    a: str = "v"  # v view | rc send receipt | pr promo | px promo-off | x cancel | cr creds


class Rcp(CallbackData, prefix="rc"):
    """Admin decision on a payment receipt (``id`` is the order id)."""

    id: int
    a: str  # ok approve | no reasons | r reason #n | c custom reason | bk back
    n: int = 0


class Hum(CallbackData, prefix="hm"):
    """Admin action on an unmatched HUMO transfer (``id`` is the transfer id)."""

    id: int
    a: str  # at attach to order o | ao attach to another (asks) | rf refunded | ig ignore
    o: int = 0


class Ful(CallbackData, prefix="f"):
    """Admin action on a paid order that is not delivered (``id`` is the order id)."""

    id: int
    a: str  # rt retry | rf retry anyway | dm deliver by hand | rd refund? | ry refund yes | bk


class Hist(CallbackData, prefix="h"):
    f: str = "all"
    page: int = 1


class Sub(CallbackData, prefix="s"):
    id: int
    a: str  # r renew | on | off


class Rev(CallbackData, prefix="r"):
    a: str  # svc | ls | w | o | st | sk
    svc: str = ""
    page: int = 1
    order: int = 0
    stars: int = 0


class Lang(CallbackData, prefix="l"):
    code: str


class Ticket(CallbackData, prefix="t"):
    id: int
    a: str  # r admin reply | c admin close | u user reply


class ReviewMod(CallbackData, prefix="rm"):
    id: int
    ok: int
