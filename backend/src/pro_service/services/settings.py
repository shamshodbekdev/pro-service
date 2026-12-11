"""Runtime (admin-editable) settings with typed defaults.

Stored in the ``settings`` table as JSON; cached in-process for a few seconds so that
every handler can read them cheaply. Bot, API and worker see the same values.
"""

from __future__ import annotations

import time
from typing import Any

from pydantic import BaseModel, Field

from pro_service.db.uow import UowFactory

I18n = dict[str, str]


def _i18n(uz: str, ru: str, en: str) -> I18n:
    return {"uz": uz, "ru": ru, "en": en}


class RuntimeSettings(BaseModel):
    brand_name: str = "Pro Service"
    bot_description: I18n = Field(
        default_factory=lambda: _i18n(
            "Pro Service — Canva, CapCut, ChatGPT, Gemini, Figma va boshqa raqamli "
            "xizmatlarga obunalar. Tez, xavfsiz, kafolatli.",
            "Pro Service — подписки на Canva, CapCut, ChatGPT, Gemini, Figma и другие "
            "цифровые сервисы. Быстро, безопасно, с гарантией.",
            "Pro Service — subscriptions for Canva, CapCut, ChatGPT, Gemini, Figma and "
            "other digital services. Fast, safe, guaranteed.",
        )
    )
    bot_short_description: I18n = Field(
        default_factory=lambda: _i18n(
            "Premium obunalar do'koni ✨",
            "Магазин премиум-подписок ✨",
            "Premium subscriptions store ✨",
        )
    )
    welcome_text: I18n = Field(
        default_factory=lambda: _i18n(
            "Premium obunalarni bir necha soniyada xarid qiling. Quyidagi menyudan tanlang 👇",
            "Покупайте премиум-подписки за пару секунд. Выберите раздел в меню 👇",
            "Buy premium subscriptions in seconds. Pick a section below 👇",
        )
    )
    support_text: I18n = Field(
        default_factory=lambda: _i18n(
            "Savolingizni yozing — administrator tez orada javob beradi.",
            "Напишите ваш вопрос — администратор скоро ответит.",
            "Write your question — an admin will reply shortly.",
        )
    )
    support_username: str = ""
    reviews_channel_id: int | None = None
    reviews_channel_url: str = ""
    post_reviews_to_channel: bool = False
    channel_check_enabled: bool = False
    # Manual card payments (ADR-0015)
    order_expiry_minutes: int = Field(default=30, ge=5, le=24 * 60)  # time to pay and send
    receipt_reminder_minutes: int = Field(default=10, ge=1, le=24 * 60)
    card_rotation: bool = False  # False: always the primary card; True: rotate active cards
    payment_instructions: I18n = Field(
        default_factory=lambda: _i18n(
            "Aynan shu summani kartaga o'tkazing, so'ng to'lov chekining skrinshotini yuboring.",
            "Переведите ровно эту сумму на карту, затем отправьте скриншот чека.",
            "Transfer exactly this amount to the card, then send a screenshot of the receipt.",
        )
    )
    # Bitrefill (ADR-0016)
    bitrefill_low_balance: float = Field(default=20.0, ge=0)  # in the account currency
    usd_uzs_rate: int = Field(default=0, ge=0)  # so'm per 1 USD; 0 = margin not shown
    referral_points_registration: int = 1
    referral_points_purchase: int = 100
    custom_emoji_enabled: bool = True
    low_stock_alerts: bool = True
    maintenance_mode: bool = False

    def text(self, field: str, lang: str) -> str:
        value: I18n = getattr(self, field)
        return value.get(lang) or value.get("uz") or ""


class SettingsService:
    def __init__(self, uow_factory: UowFactory, *, ttl: float = 5.0) -> None:
        self._uow_factory = uow_factory
        self._ttl = ttl
        self._cache: RuntimeSettings | None = None
        self._loaded_at = 0.0

    async def get(self, *, fresh: bool = False) -> RuntimeSettings:
        if not fresh and self._cache and time.monotonic() - self._loaded_at < self._ttl:
            return self._cache
        async with self._uow_factory() as uow:
            raw = await uow.settings.all()
        known = {k: v for k, v in raw.items() if k in RuntimeSettings.model_fields}
        self._cache = RuntimeSettings.model_validate(known)
        self._loaded_at = time.monotonic()
        return self._cache

    async def update(self, changes: dict[str, Any], *, admin_id: int) -> RuntimeSettings:
        current = await self.get(fresh=True)
        merged = current.model_copy(update=changes)
        validated = RuntimeSettings.model_validate(merged.model_dump())
        dumped = validated.model_dump(mode="json")
        async with self._uow_factory() as uow:
            for key in changes:
                await uow.settings.upsert(key, dumped[key], updated_by=admin_id)
            uow.audit.record(admin_id, "settings.update", "settings", None, {"keys": list(changes)})
            await uow.commit()
        self.invalidate()
        return await self.get(fresh=True)

    def invalidate(self) -> None:
        self._cache = None
