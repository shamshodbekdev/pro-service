"""Connect the HUMO account from the admin panel (super admins only, ADR-0018).

Steps: api_id + api_hash + phone → Telegram sends a login code → the admin types the code
→ (two-step verification password, never stored) → the Telethon ``StringSession`` is
saved encrypted and the listener picks it up by itself.

Between steps the half-finished login (including ``phone_code_hash`` and the temporary
session) lives encrypted in Redis for 10 minutes, so it works with any worker and
survives nothing longer than that.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from redis.asyncio import Redis
from telethon import errors as tg_errors

from pro_service.core.exceptions import AppError, ConflictError, ValidationError
from pro_service.core.logging import get_logger
from pro_service.core.security import SecretBox
from pro_service.humo.accounts import AccountStore

log = get_logger(__name__)

PENDING = "ps:humo:login"
PENDING_TTL = 600


class TelegramLike(Protocol):
    """The part of ``telethon.TelegramClient`` the wizard uses (faked in tests)."""

    session: Any

    async def connect(self) -> None: ...
    async def disconnect(self) -> None: ...
    async def send_code_request(self, phone: str) -> Any: ...
    async def sign_in(self, *args: Any, **kwargs: Any) -> Any: ...
    async def get_me(self) -> Any: ...
    async def get_entity(self, entity: str) -> Any: ...
    async def get_messages(self, entity: Any, limit: int = ...) -> Any: ...
    async def log_out(self) -> bool: ...


ClientFactory = Callable[[str, int, str], TelegramLike]


def telethon_client(session: str, api_id: int, api_hash: str) -> TelegramLike:
    from telethon import TelegramClient
    from telethon.sessions import StringSession

    client: TelegramLike = TelegramClient(
        StringSession(session or None), api_id, api_hash, receive_updates=False
    )
    return client


@dataclass(frozen=True, slots=True)
class LoginStep:
    step: str  # code | password | done
    account_name: str = ""
    bot_dialog: bool | None = None
    code_via: str = ""  # app | sms | other


@dataclass(frozen=True, slots=True)
class BotCheck:
    reachable: bool
    has_dialog: bool
    last_message_at: datetime | None = None
    error: str | None = None


def _map_error(exc: Exception) -> AppError:
    """Telegram errors → messages the admin can act on."""
    if isinstance(exc, tg_errors.FloodWaitError):
        return ConflictError("humo_flood_wait", seconds=str(exc.seconds))
    if isinstance(exc, tg_errors.PhoneNumberInvalidError):
        return ValidationError("humo_phone_invalid")
    if isinstance(exc, tg_errors.PhoneNumberBannedError | tg_errors.UserDeactivatedBanError):
        return ConflictError("humo_phone_banned")
    if isinstance(exc, tg_errors.PhoneNumberUnoccupiedError):
        return ValidationError("humo_phone_unregistered")
    if isinstance(exc, tg_errors.ApiIdInvalidError):
        return ValidationError("humo_api_invalid")
    if isinstance(exc, tg_errors.PhoneCodeInvalidError | tg_errors.PhoneCodeEmptyError):
        return ValidationError("humo_code_invalid")
    if isinstance(exc, tg_errors.PhoneCodeExpiredError):
        return ConflictError("humo_code_expired")
    if isinstance(exc, tg_errors.PasswordHashInvalidError):
        return ValidationError("humo_password_invalid")
    if isinstance(exc, tg_errors.PhoneNumberFloodError | tg_errors.PhonePasswordFloodError):
        return ConflictError("humo_too_many_attempts")
    if isinstance(exc, tg_errors.SendCodeUnavailableError | tg_errors.AuthRestartError):
        return ConflictError("humo_code_unavailable")
    if isinstance(exc, ConnectionError | OSError | TimeoutError):
        return ConflictError("humo_network")
    return ConflictError("humo_login_failed")


class LoginWizard:
    def __init__(
        self,
        redis: Redis,
        box: SecretBox,
        store: AccountStore,
        *,
        bot_username: Callable[[], Any],
        client_factory: ClientFactory = telethon_client,
    ) -> None:
        self._redis = redis
        self._box = box
        self._store = store
        self._bot_username = bot_username  # async () -> str
        self._factory = client_factory

    # ------------------------------------------------------------------ state

    async def _save(self, state: dict[str, Any]) -> None:
        await self._redis.set(PENDING, self._box.encrypt(json.dumps(state)), ex=PENDING_TTL)

    async def _load(self, admin_id: int) -> dict[str, Any]:
        raw = await self._redis.get(PENDING)
        if not raw:
            raise ConflictError("humo_login_expired")
        token = raw if isinstance(raw, bytes) else raw.encode()
        state: dict[str, Any] = json.loads(self._box.decrypt(token))
        if state.get("admin") != admin_id:
            raise ConflictError("humo_login_other_admin")
        return state

    async def pending_step(self, admin_id: int) -> str | None:
        try:
            state = await self._load(admin_id)
        except ConflictError:
            return None
        return str(state.get("step"))

    async def cancel(self) -> None:
        await self._redis.delete(PENDING)

    # ------------------------------------------------------------------ steps

    async def start(self, api_id: int, api_hash: str, phone: str, *, admin_id: int) -> LoginStep:
        api_hash = api_hash.strip()
        phone = "+" + "".join(ch for ch in phone if ch.isdigit())
        if api_id <= 0 or len(api_hash) != 32 or not all(c in "0123456789abcdef" for c in api_hash):
            raise ValidationError("humo_api_invalid")
        if not 9 <= len(phone) <= 16:
            raise ValidationError("humo_phone_invalid")
        client = self._factory("", api_id, api_hash)
        try:
            await client.connect()
            sent = await client.send_code_request(phone)
            session = client.session.save()
        except Exception as exc:
            log.warning("humo.login_code_failed", error=type(exc).__name__)
            raise _map_error(exc) from None
        finally:
            await client.disconnect()
        via = type(getattr(sent, "type", None)).__name__.lower()
        await self._save(
            {
                "step": "code",
                "admin": admin_id,
                "api_id": api_id,
                "api_hash": api_hash,
                "phone": phone,
                "hash": sent.phone_code_hash,
                "session": session,
            }
        )
        log.info("humo.login_code_sent", admin_id=admin_id)
        return LoginStep("code", code_via="app" if "app" in via else "sms" if "sms" in via else "")

    async def submit_code(self, code: str, *, admin_id: int) -> LoginStep:
        state = await self._load(admin_id)
        if state["step"] != "code":
            raise ConflictError("humo_login_step")
        code = "".join(ch for ch in code if ch.isdigit())
        if not 4 <= len(code) <= 8:
            raise ValidationError("humo_code_invalid")
        client = self._factory(state["session"], state["api_id"], state["api_hash"])
        try:
            await client.connect()
            try:
                await client.sign_in(phone=state["phone"], code=code, phone_code_hash=state["hash"])
            except tg_errors.SessionPasswordNeededError:
                state["step"] = "password"
                state["session"] = client.session.save()
                await self._save(state)
                return LoginStep("password")
            return await self._finish(client, state, admin_id)
        except AppError:
            raise
        except Exception as exc:
            if isinstance(exc, tg_errors.PhoneCodeExpiredError):
                await self.cancel()
            log.warning("humo.login_code_rejected", error=type(exc).__name__)
            raise _map_error(exc) from None
        finally:
            await client.disconnect()

    async def submit_password(self, password: str, *, admin_id: int) -> LoginStep:
        state = await self._load(admin_id)
        if state["step"] != "password":
            raise ConflictError("humo_login_step")
        if not password:
            raise ValidationError("humo_password_invalid")
        client = self._factory(state["session"], state["api_id"], state["api_hash"])
        try:
            await client.connect()
            await client.sign_in(password=password)
            return await self._finish(client, state, admin_id)
        except AppError:
            raise
        except Exception as exc:
            log.warning("humo.login_password_rejected", error=type(exc).__name__)
            raise _map_error(exc) from None
        finally:
            await client.disconnect()

    async def _finish(
        self, client: TelegramLike, state: dict[str, Any], admin_id: int
    ) -> LoginStep:
        me = await client.get_me()
        name = " ".join(
            part for part in (getattr(me, "first_name", ""), getattr(me, "last_name", "")) if part
        )
        username = getattr(me, "username", None)
        label = f"{name} (@{username})" if username else name or "Telegram"
        check = await self._check_bot(client)
        await self._store.save(
            api_id=int(state["api_id"]),
            api_hash=str(state["api_hash"]),
            phone=str(state["phone"]),
            session=client.session.save(),
            tg_user_id=getattr(me, "id", None),
            account_name=label,
            admin_id=admin_id,
        )
        await self.cancel()
        log.info("humo.connected", admin_id=admin_id)
        return LoginStep("done", account_name=label, bot_dialog=check.has_dialog)

    # ------------------------------------------------------------------ account

    async def _check_bot(self, client: TelegramLike) -> BotCheck:
        username = await self._bot_username()
        try:
            entity = await client.get_entity(username)
        except Exception as exc:
            return BotCheck(False, False, error=type(exc).__name__)
        try:
            messages = await client.get_messages(entity, limit=1)
        except Exception as exc:
            return BotCheck(True, False, error=type(exc).__name__)
        first = messages[0] if messages else None
        return BotCheck(True, first is not None, getattr(first, "date", None))

    async def check_bot(self) -> BotCheck:
        config = await self._store.config()
        if config is None:
            return BotCheck(False, False, error="not_connected")
        client = self._factory(config.session, config.api_id, config.api_hash)
        try:
            await client.connect()
            return await self._check_bot(client)
        except Exception as exc:
            return BotCheck(False, False, error=type(exc).__name__)
        finally:
            await client.disconnect()

    async def disconnect(self, *, admin_id: int) -> None:
        """Log the account out of Telegram (best effort) and wipe the session."""
        config = await self._store.config()
        if config is not None:
            client = self._factory(config.session, config.api_id, config.api_hash)
            try:
                await client.connect()
                await client.log_out()
            except Exception as exc:
                log.warning("humo.logout_failed", error=type(exc).__name__)
            finally:
                await client.disconnect()
        await self._store.wipe(admin_id=admin_id)
        await self.cancel()
