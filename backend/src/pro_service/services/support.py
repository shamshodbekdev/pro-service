"""Support tickets: user ↔ admins conversation."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from pro_service.core.exceptions import NotFoundError, ValidationError
from pro_service.db.base import utcnow
from pro_service.db.models import SupportTicket, TicketMessage
from pro_service.db.uow import UowFactory
from pro_service.domain.enums import MediaType, MessageSender, TicketStatus

MAX_TEXT = 4000


@dataclass(frozen=True, slots=True)
class TicketPost:
    ticket: SupportTicket
    message: TicketMessage
    created: bool


class SupportService:
    def __init__(self, uow: UowFactory) -> None:
        self._uow = uow

    async def user_message(
        self,
        user_id: int,
        text: str | None,
        *,
        media_type: MediaType = MediaType.NONE,
        media_file_id: str | None = None,
    ) -> TicketPost:
        body = (text or "").strip()[:MAX_TEXT] or None
        if body is None and media_type is MediaType.NONE:
            raise ValidationError("invalid")
        now = utcnow()
        async with self._uow() as uow:
            ticket = await uow.support.open_for_user(user_id)
            created = ticket is None
            if ticket is None:
                ticket = SupportTicket(
                    user_id=user_id,
                    status=TicketStatus.OPEN,
                    subject=(body or "📎")[:120],
                    last_message_at=now,
                )
                uow.support.add(ticket)
                await uow.flush()
            ticket.status = TicketStatus.OPEN
            ticket.last_message_at = now
            message = TicketMessage(
                ticket_id=ticket.id,
                sender=MessageSender.USER,
                author_id=user_id,
                text=body,
                media_type=media_type,
                media_file_id=media_file_id,
            )
            uow.session.add(message)
            await uow.commit()
            user = await uow.users.get(user_id)
            if user is not None:
                ticket.user = user
            return TicketPost(ticket, message, created)

    async def admin_reply(
        self,
        ticket_id: int,
        admin_id: int,
        text: str | None,
        *,
        media_type: MediaType = MediaType.NONE,
        media_file_id: str | None = None,
    ) -> TicketPost:
        body = (text or "").strip()[:MAX_TEXT] or None
        if body is None and media_type is MediaType.NONE:
            raise ValidationError("invalid")
        async with self._uow() as uow:
            ticket = await uow.support.get(ticket_id, for_update=True)
            if ticket is None:
                raise NotFoundError()
            ticket.status = TicketStatus.ANSWERED
            ticket.assigned_admin_id = ticket.assigned_admin_id or admin_id
            ticket.last_message_at = utcnow()
            message = TicketMessage(
                ticket_id=ticket.id,
                sender=MessageSender.ADMIN,
                author_id=admin_id,
                text=body,
                media_type=media_type,
                media_file_id=media_file_id,
            )
            uow.session.add(message)
            uow.audit.record(admin_id, "ticket.reply", "ticket", ticket.id)
            await uow.commit()
            return TicketPost(ticket, message, False)

    async def close(self, ticket_id: int, *, by_admin: int | None = None) -> SupportTicket:
        async with self._uow() as uow:
            ticket = await uow.support.get(ticket_id, for_update=True)
            if ticket is None:
                raise NotFoundError()
            ticket.status = TicketStatus.CLOSED
            if by_admin is not None:
                uow.audit.record(by_admin, "ticket.close", "ticket", ticket.id)
            await uow.commit()
            return ticket

    async def get(self, ticket_id: int) -> SupportTicket:
        async with self._uow() as uow:
            ticket = await uow.support.get(ticket_id)
        if ticket is None:
            raise NotFoundError()
        return ticket

    async def messages(self, ticket_id: int) -> Sequence[TicketMessage]:
        async with self._uow() as uow:
            return await uow.support.messages(ticket_id)

    async def user_tickets(self, user_id: int) -> Sequence[SupportTicket]:
        async with self._uow() as uow:
            return await uow.support.list_for_user(user_id)
