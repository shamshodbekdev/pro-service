"""Payment cards customers transfer money to (super admins manage them)."""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

from pro_service.core.exceptions import NotFoundError, ValidationError
from pro_service.db.models import PaymentCard
from pro_service.db.uow import UnitOfWork, UowFactory
from pro_service.domain.enums import CardType

_DIGITS = re.compile(r"\D")


def normalize_number(raw: str) -> str:
    digits = _DIGITS.sub("", raw or "")
    if not 12 <= len(digits) <= 19:
        raise ValidationError("card_number_invalid")
    return digits


def format_number(number: str) -> str:
    """``8600123412341234`` → ``8600 1234 1234 1234`` (groups of four)."""
    return " ".join(number[i : i + 4] for i in range(0, len(number), 4))


@dataclass(slots=True)
class CardInput:
    number: str
    holder_name: str
    card_type: CardType = CardType.HUMO
    bank: str = ""
    is_primary: bool = False
    is_active: bool = True
    label: str = ""
    auto_enabled: bool = False


class CardService:
    """One card list for receipt and automatic (HUMO) payments.

    Every change bumps the listener's configuration version, so watched cards are added
    or removed on the running listener without a restart.
    """

    def __init__(self, uow: UowFactory, on_change: Callable[[], Awaitable[None]] | None = None):
        self._uow = uow
        self._on_change = on_change

    async def _changed(self) -> None:
        if self._on_change is not None:
            await self._on_change()

    async def list(self) -> Sequence[PaymentCard]:
        async with self._uow() as uow:
            return await uow.cards.all()

    async def active_count(self) -> int:
        async with self._uow() as uow:
            return len(await uow.cards.active())

    async def save(
        self, data: CardInput, *, admin_id: int, card_id: int | None = None
    ) -> PaymentCard:
        number = normalize_number(data.number)
        holder = " ".join(data.holder_name.split())[:128]
        if not holder:
            raise ValidationError("card_holder_required")
        async with self._uow() as uow:
            if card_id is None:
                card = PaymentCard(number=number, holder_name=holder)
                uow.cards.add(card)
            else:
                found = await uow.cards.get(card_id, for_update=True)
                if found is None:
                    raise NotFoundError()
                card = found
            card.number = number
            card.holder_name = holder
            card.card_type = data.card_type
            card.bank = data.bank.strip()[:64]
            card.is_active = data.is_active
            card.is_primary = data.is_primary and data.is_active
            card.label = " ".join(data.label.split())[:64]
            card.auto_enabled = data.auto_enabled
            if card.auto_enabled and card.card_type is not CardType.HUMO:
                raise ValidationError("card_auto_humo_only")
            if card.auto_enabled and card.is_active:
                # Matching uses the last four digits: two watched cards must differ there.
                for other in await uow.cards.active():
                    if other.id != card.id and other.auto_enabled and other.last4 == card.last4:
                        raise ValidationError("card_last4_duplicate")
            await uow.flush()
            await self._one_primary(uow, card)
            uow.audit.record(
                admin_id,
                "card.create" if card_id is None else "card.update",
                "card",
                card.id,
                {
                    "card": card.masked,
                    "active": card.is_active,
                    "primary": card.is_primary,
                    "auto": card.auto_enabled,
                },
            )
            await uow.commit()
        await self._changed()
        return card

    async def delete(self, card_id: int, *, admin_id: int) -> None:
        async with self._uow() as uow:
            card = await uow.cards.get(card_id, for_update=True)
            if card is None:
                raise NotFoundError()
            masked = card.masked
            await uow.cards.delete(card)
            uow.audit.record(admin_id, "card.delete", "card", card_id, {"card": masked})
            await uow.commit()
        await self._changed()

    @staticmethod
    async def _one_primary(uow: UnitOfWork, chosen: PaymentCard) -> None:
        """At most one primary card; if none is primary, the first active one becomes it."""
        cards = list(await uow.cards.all())
        if chosen.is_primary:
            for card in cards:
                if card.id != chosen.id:
                    card.is_primary = False
        active = [c for c in cards if c.is_active]
        if active and not any(c.is_primary for c in active):
            active[0].is_primary = True
