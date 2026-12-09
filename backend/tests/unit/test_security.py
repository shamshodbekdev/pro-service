import json
import time
from urllib.parse import urlencode

import pytest

from pro_service.core.exceptions import AuthError
from pro_service.core.security import SecretBox, sign_init_data, validate_init_data

TOKEN = "123456:TEST"


def make_init_data(user_id: int = 42, *, auth_date: int | None = None, token: str = TOKEN) -> str:
    fields = {
        "auth_date": str(auth_date if auth_date is not None else int(time.time())),
        "query_id": "AAE",
        "user": json.dumps({"id": user_id, "first_name": "Ann", "language_code": "ru"}),
    }
    fields["hash"] = sign_init_data(fields, token)
    return urlencode(fields)


def test_valid_init_data() -> None:
    data = validate_init_data(make_init_data(), TOKEN, max_age_seconds=86400)
    assert data.user.id == 42
    assert data.user.language_code == "ru"


def test_tampered_init_data_is_rejected() -> None:
    raw = make_init_data().replace("%22id%22%3A+42", "%22id%22%3A+43")
    with pytest.raises(AuthError, match="bad_signature"):
        validate_init_data(raw, TOKEN, max_age_seconds=86400)


def test_wrong_token_is_rejected() -> None:
    with pytest.raises(AuthError, match="bad_signature"):
        validate_init_data(make_init_data(token="999:OTHER"), TOKEN, max_age_seconds=86400)


def test_expired_init_data_is_rejected() -> None:
    old = int(time.time()) - 86401
    with pytest.raises(AuthError, match="expired"):
        validate_init_data(make_init_data(auth_date=old), TOKEN, max_age_seconds=86400)


def test_future_init_data_is_rejected() -> None:
    with pytest.raises(AuthError, match="future"):
        validate_init_data(
            make_init_data(auth_date=int(time.time()) + 3600), TOKEN, max_age_seconds=86400
        )


@pytest.mark.parametrize("raw", ["", "auth_date=1", "hash=abc"])
def test_malformed_init_data(raw: str) -> None:
    with pytest.raises(AuthError):
        validate_init_data(raw, TOKEN, max_age_seconds=86400)


def test_missing_user_is_rejected() -> None:
    fields = {"auth_date": str(int(time.time()))}
    fields["hash"] = sign_init_data(fields, TOKEN)
    with pytest.raises(AuthError, match="user_missing"):
        validate_init_data(urlencode(fields), TOKEN, max_age_seconds=86400)


def test_secret_box_roundtrip(secret_box: SecretBox) -> None:
    token = secret_box.encrypt("login:pass")
    assert b"login" not in token
    assert secret_box.decrypt(token) == "login:pass"
