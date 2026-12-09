"""Security primitives: Telegram Mini App ``initData`` validation and at-rest encryption."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qsl

from cryptography.fernet import Fernet, InvalidToken

from pro_service.core.exceptions import AuthError


@dataclass(frozen=True, slots=True)
class WebAppUser:
    id: int
    first_name: str
    last_name: str | None = None
    username: str | None = None
    language_code: str | None = None
    is_premium: bool = False
    photo_url: str | None = None


@dataclass(frozen=True, slots=True)
class InitData:
    user: WebAppUser
    auth_date: int
    query_id: str | None = None
    start_param: str | None = None
    raw: dict[str, str] = field(default_factory=dict, repr=False)


def _secret_key(bot_token: str) -> bytes:
    return hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()


def sign_init_data(fields: dict[str, str], bot_token: str) -> str:
    """Compute the ``hash`` for the given fields. Used by tests and local tooling."""
    check_string = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    return hmac.new(_secret_key(bot_token), check_string.encode(), hashlib.sha256).hexdigest()


def validate_init_data(
    init_data: str, bot_token: str, *, max_age_seconds: int, now: float | None = None
) -> InitData:
    """Validate Mini App ``initData`` as described in the Telegram docs.

    Raises :class:`AuthError` when the signature is wrong, the data is stale or the
    user payload is missing. The returned user id is the only identity the API trusts.
    """
    if not init_data:
        raise AuthError("init_data_missing")
    pairs = dict(parse_qsl(init_data, keep_blank_values=True, strict_parsing=False))
    received_hash = pairs.pop("hash", None)
    if not received_hash:
        raise AuthError("init_data_hash_missing")
    # Note: the Ed25519 ``signature`` field (third-party validation) stays in the check string.
    expected = sign_init_data(pairs, bot_token)
    if not hmac.compare_digest(expected, received_hash):
        raise AuthError("init_data_bad_signature")
    try:
        auth_date = int(pairs.get("auth_date", "0"))
    except ValueError as exc:
        raise AuthError("init_data_bad_auth_date") from exc
    current = time.time() if now is None else now
    if auth_date <= 0 or current - auth_date > max_age_seconds:
        raise AuthError("init_data_expired")
    if auth_date - current > 300:
        raise AuthError("init_data_from_future")
    try:
        user_raw: dict[str, Any] = json.loads(pairs["user"])
        user = WebAppUser(
            id=int(user_raw["id"]),
            first_name=str(user_raw.get("first_name", "")),
            last_name=user_raw.get("last_name"),
            username=user_raw.get("username"),
            language_code=user_raw.get("language_code"),
            is_premium=bool(user_raw.get("is_premium", False)),
            photo_url=user_raw.get("photo_url"),
        )
    except (KeyError, ValueError, TypeError) as exc:
        raise AuthError("init_data_user_missing") from exc
    return InitData(
        user=user,
        auth_date=auth_date,
        query_id=pairs.get("query_id"),
        start_param=pairs.get("start_param"),
        raw=pairs,
    )


class SecretBox:
    """Fernet wrapper for stock items and other secrets stored in the database."""

    def __init__(self, key: str) -> None:
        self._fernet = Fernet(key.encode())

    def encrypt(self, plaintext: str) -> bytes:
        return self._fernet.encrypt(plaintext.encode())

    def decrypt(self, token: bytes) -> str:
        try:
            return self._fernet.decrypt(token).decode()
        except InvalidToken as exc:  # pragma: no cover - only on key rotation mistakes
            raise ValueError("stock item cannot be decrypted with the configured key") from exc
