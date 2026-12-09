from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import select

from pro_service.db.models import SupportTicket, TicketMessage
from pro_service.db.repositories.base import Repository
from pro_service.domain.enums import TicketStatus


class SupportRepository(Repository[SupportTicket]):
    model = SupportTicket

    async def open_for_user(self, user_id: int) -> SupportTicket | None:
        stmt = (
            select(SupportTicket)
            .where(SupportTicket.user_id == user_id, SupportTicket.status != TicketStatus.CLOSED)
            .order_by(SupportTicket.id.desc())
            .limit(1)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def messages(self, ticket_id: int, limit: int = 100) -> Sequence[TicketMessage]:
        stmt = (
            select(TicketMessage)
            .where(TicketMessage.ticket_id == ticket_id)
            .order_by(TicketMessage.id)
            .limit(limit)
        )
        return (await self.session.execute(stmt)).scalars().all()

    async def list_for_user(self, user_id: int, limit: int = 20) -> Sequence[SupportTicket]:
        stmt = (
            select(SupportTicket)
            .where(SupportTicket.user_id == user_id)
            .order_by(SupportTicket.last_message_at.desc())
            .limit(limit)
        )
        return (await self.session.execute(stmt)).scalars().all()
