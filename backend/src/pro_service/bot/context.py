from __future__ import annotations

from pro_service.bot.ui import UI
from pro_service.domain.enums import Language
from pro_service.services.registry import Services


class UIFactory:
    def __init__(self, services: Services) -> None:
        self._s = services

    async def for_lang(self, lang: str | None) -> UI:
        return UI(
            lang=Language.parse(lang).value,
            tr=self._s.container.translator,
            emoji=await self._s.emoji.registry(),
            runtime=await self._s.container.runtime.get(),
            settings=self._s.container.settings,
        )

    async def for_user(self, user_id: int) -> UI:
        user = await self._s.accounts.get(user_id)
        return await self.for_lang(user.language if user else None)
