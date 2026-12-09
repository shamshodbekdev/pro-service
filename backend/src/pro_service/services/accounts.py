"""User accounts: first contact, registration, language, admin roles."""

from __future__ import annotations

import re
from dataclasses import dataclass

from pro_service.core.exceptions import ValidationError
from pro_service.db.base import utcnow
from pro_service.db.models import User
from pro_service.db.uow import UowFactory
from pro_service.domain.enums import AdminRole, Language, ReferralKind
from pro_service.services.referral import award_referral
from pro_service.services.settings import SettingsService

_NAME_RE = re.compile(r"^[\w\s'`ʻʼ‘’.\-]{2,64}$", re.UNICODE)


@dataclass(frozen=True, slots=True)
class TelegramProfile:
    id: int
    first_name: str
    last_name: str | None = None
    username: str | None = None
    language_code: str | None = None


@dataclass(frozen=True, slots=True)
class RegistrationResult:
    user: User
    referrer_id: int | None
    referrer_awarded: bool


def normalize_phone(raw: str) -> str:
    digits = re.sub(r"\D", "", raw or "")
    if not 9 <= len(digits) <= 15:
        raise ValidationError("phone_invalid")
    return f"+{digits}"


def validate_name(raw: str) -> str:
    name = " ".join((raw or "").split())
    if not _NAME_RE.match(name) or name.isdigit():
        raise ValidationError("name_invalid")
    return name


class AccountService:
    def __init__(
        self, uow: UowFactory, runtime: SettingsService, super_admin_ids: list[int]
    ) -> None:
        self._uow = uow
        self._runtime = runtime
        self._super_admins = frozenset(super_admin_ids)

    async def touch(self, profile: TelegramProfile, *, start_payload: str | None = None) -> User:
        """Create or refresh the user from a Telegram update.

        A referrer is attached only when the user is seen for the very first time,
        and never to themselves.
        """
        now = utcnow()
        async with self._uow() as uow:
            user = await uow.users.get(profile.id)
            if user is None:
                user = User(
                    id=profile.id,
                    first_name=profile.first_name[:128],
                    last_name=(profile.last_name or None) and profile.last_name[:128],
                    username=profile.username,
                    language=Language.parse(profile.language_code).value,
                    last_seen_at=now,
                )
                referrer_id = parse_referrer(start_payload)
                if referrer_id and referrer_id != profile.id:
                    referrer = await uow.users.get(referrer_id)
                    if referrer is not None and referrer.is_registered:
                        user.referrer_id = referrer_id
                uow.users.add(user)
            else:
                user.first_name = profile.first_name[:128]
                user.last_name = (profile.last_name or None) and profile.last_name[:128]
                user.username = profile.username
                user.last_seen_at = now
                user.bot_blocked = False
            await uow.commit()
            return user

    async def get(self, user_id: int) -> User | None:
        async with self._uow() as uow:
            return await uow.users.get(user_id)

    async def set_language(self, user_id: int, language: str) -> User:
        lang = Language.parse(language)
        async with self._uow() as uow:
            user = await uow.users.get(user_id)
            if user is None:
                raise ValidationError("not_registered")
            user.language = lang.value
            user.language_selected = True
            await uow.commit()
            return user

    async def register(self, user_id: int, *, full_name: str, phone: str) -> RegistrationResult:
        name = validate_name(full_name)
        phone_norm = normalize_phone(phone)
        settings = await self._runtime.get()
        async with self._uow() as uow:
            user = await uow.users.get(user_id, for_update=True)
            if user is None:
                raise ValidationError("not_registered")
            first_time = user.registered_at is None
            user.full_name = name
            user.phone = phone_norm
            awarded = False
            if first_time:
                user.registered_at = utcnow()
                if user.referrer_id:
                    awarded = await award_referral(
                        uow,
                        referrer_id=user.referrer_id,
                        referee_id=user.id,
                        kind=ReferralKind.REGISTERED,
                        points=settings.referral_points_registration,
                    )
            await uow.commit()
            return RegistrationResult(user, user.referrer_id if awarded else None, awarded)

    async def admin_role(self, user_id: int) -> AdminRole | None:
        if user_id in self._super_admins:
            return AdminRole.SUPER_ADMIN
        async with self._uow() as uow:
            admin = await uow.admins.get(user_id)
            return admin.role if admin else None

    async def admin_ids(self, minimum: AdminRole = AdminRole.SUPPORT) -> list[int]:
        async with self._uow() as uow:
            admins = await uow.admins.list()
        ids = {a.user_id for a in admins if a.role.rank >= minimum.rank}
        return sorted(ids | self._super_admins)

    async def mark_blocked(self, user_id: int) -> None:
        async with self._uow() as uow:
            await uow.users.mark_bot_blocked(user_id)
            await uow.commit()


def parse_referrer(payload: str | None) -> int | None:
    if payload and payload.startswith("ref_"):
        tail = payload[4:]
        if tail.isdigit():
            return int(tail)
    return None
