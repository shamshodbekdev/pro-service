"""Central emoji registry.

Every emoji used by the bot is addressed by a stable key. Each key has a normal-emoji
fallback and an optional Telegram *custom* (premium) emoji id that admins can set from
the admin panel. Custom emoji are only rendered when the ``custom_emoji_enabled``
setting is on; the Bot API only allows them for bots that bought a Fragment username
or whose owner has Telegram Premium (see docs/adr/0004-custom-emoji-fallback.md).
"""

from __future__ import annotations

from dataclasses import dataclass
from html import escape


@dataclass(frozen=True, slots=True)
class EmojiDef:
    fallback: str
    description: str
    custom_emoji_id: str | None = None


DEFAULT_EMOJI: dict[str, EmojiDef] = {
    # navigation / menu
    "menu.subscriptions": EmojiDef("🛍", "Main menu: subscriptions"),
    "menu.history": EmojiDef("🧾", "Main menu: purchase history"),
    "menu.profile": EmojiDef("👤", "Main menu: profile"),
    "menu.expiry": EmojiDef("⏳", "Main menu: subscription end"),
    "menu.reviews": EmojiDef("⭐", "Main menu: reviews"),
    "menu.contest": EmojiDef("🏆", "Main menu: contest"),
    "menu.rating": EmojiDef("📊", "Main menu: rating"),
    "menu.support": EmojiDef("💬", "Main menu: contact admin"),
    "menu.language": EmojiDef("🌐", "Main menu: language"),
    "menu.webapp": EmojiDef("✨", "Open Mini App"),
    "nav.back": EmojiDef("⬅️", "Back button"),
    "nav.home": EmojiDef("🏠", "Home button"),
    "nav.next": EmojiDef("➡️", "Next page"),
    "nav.prev": EmojiDef("⬅️", "Previous page"),
    "nav.refresh": EmojiDef("🔄", "Refresh"),
    "nav.search": EmojiDef("🔎", "Search"),
    # commerce
    "shop.all": EmojiDef("🗂", "All products"),
    "shop.mine": EmojiDef("📦", "My subscriptions"),
    "shop.buy": EmojiDef("🛒", "Buy button"),
    "shop.price": EmojiDef("💰", "Price"),
    "shop.duration": EmojiDef("📅", "Duration"),
    "shop.stock": EmojiDef("📦", "Stock left"),
    "shop.sold": EmojiDef("🔥", "Sold count"),
    "shop.discount": EmojiDef("🏷", "Discount badge"),
    "shop.autorenew": EmojiDef("🔁", "Auto-renew"),
    "shop.promo": EmojiDef("🎟", "Promo code"),
    "pay.payme": EmojiDef("💳", "Payme"),
    "pay.click": EmojiDef("💠", "Click"),
    "pay.timer": EmojiDef("⏱", "Payment timer"),
    "pay.test": EmojiDef("🧪", "Test mode badge"),
    "status.ok": EmojiDef("✅", "Success"),
    "status.fail": EmojiDef("❌", "Failure"),
    "status.wait": EmojiDef("⏳", "Pending"),
    "status.warn": EmojiDef("⚠️", "Warning"),
    "status.gift": EmojiDef("🎁", "Delivered / gift"),
    "misc.star": EmojiDef("⭐", "Rating star"),
    "misc.channel": EmojiDef("📢", "Channel"),
    "misc.phone": EmojiDef("📱", "Phone"),
    "misc.id": EmojiDef("🆔", "Identifier"),
    "misc.calendar": EmojiDef("🗓", "Date"),
    "misc.money": EmojiDef("💵", "Money"),
    "misc.users": EmojiDef("👥", "Users / friends"),
    "misc.link": EmojiDef("🔗", "Link"),
    "misc.wave": EmojiDef("👋", "Greeting"),
    "medal.1": EmojiDef("🥇", "First place"),
    "medal.2": EmojiDef("🥈", "Second place"),
    "medal.3": EmojiDef("🥉", "Third place"),
    "admin.panel": EmojiDef("🛠", "Admin panel"),
}


class EmojiRegistry:
    """Resolved registry (defaults + admin overrides)."""

    def __init__(
        self,
        overrides: dict[str, tuple[str | None, str]] | None = None,
        *,
        custom_enabled: bool = False,
    ) -> None:
        self.custom_enabled = custom_enabled
        self._entries: dict[str, EmojiDef] = dict(DEFAULT_EMOJI)
        for key, (custom_id, fallback) in (overrides or {}).items():
            base = self._entries.get(key)
            self._entries[key] = EmojiDef(
                fallback=fallback or (base.fallback if base else "•"),
                description=base.description if base else key,
                custom_emoji_id=custom_id or None,
            )

    def fallback(self, key: str) -> str:
        entry = self._entries.get(key)
        return entry.fallback if entry else ""

    def custom_id(self, key: str) -> str | None:
        if not self.custom_enabled:
            return None
        entry = self._entries.get(key)
        return entry.custom_emoji_id if entry else None

    def html(self, key: str) -> str:
        """Emoji for an HTML-formatted message (``<tg-emoji>`` when available)."""
        fb = self.fallback(key)
        cid = self.custom_id(key)
        if cid and fb:
            return f'<tg-emoji emoji-id="{escape(cid)}">{fb}</tg-emoji>'
        return fb

    def custom_html(self, custom_id: str | None, fallback: str) -> str:
        """Same as :meth:`html` for per-entity (product/category) emoji."""
        if self.custom_enabled and custom_id:
            return f'<tg-emoji emoji-id="{escape(custom_id)}">{fallback}</tg-emoji>'
        return fallback

    def entity_custom_id(self, custom_id: str | None) -> str | None:
        return custom_id if self.custom_enabled and custom_id else None

    def items(self) -> list[tuple[str, EmojiDef]]:
        return sorted(self._entries.items())
