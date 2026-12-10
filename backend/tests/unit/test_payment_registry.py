from __future__ import annotations

import pytest
from pydantic import SecretStr
from pydantic import ValidationError as PydanticValidationError

from pro_service.core.config import PaymentMode, Settings
from pro_service.core.exceptions import ValidationError
from pro_service.domain.enums import PaymentMethod
from pro_service.payments.registry import PaymentRegistry


def _registry(mode: PaymentMode) -> PaymentRegistry:
    # model_copy skips validation: live settings are refused until Stage 2 ships providers,
    # but the registry's routing is tested ahead of that.
    return PaymentRegistry(_settings().model_copy(update={"payment_mode": mode}))


def _settings(**overrides: object) -> Settings:
    return Settings(
        bot_token=SecretStr("1:x"),
        database_url=SecretStr("postgresql+asyncpg://u:p@127.0.0.1/db"),
        stock_encryption_key=SecretStr("k" * 44),
        _env_file=None,  # type: ignore[call-arg]
        **overrides,  # type: ignore[arg-type]
    )


def test_live_mode_is_refused_until_providers_exist() -> None:
    with pytest.raises(PydanticValidationError, match="Stage 2"):
        _settings(payment_mode=PaymentMode.LIVE)


def test_demo_environment_always_wins() -> None:
    registry = _registry(PaymentMode.DEMO)
    # An admin asking for live payments cannot override PAYMENT_MODE=demo.
    assert registry.effective_mode(PaymentMode.LIVE) is PaymentMode.DEMO
    for method in PaymentMethod:
        assert registry.provider_for(method, PaymentMode.LIVE).name == "demo"


def test_live_environment_uses_real_providers_and_lookup_by_name() -> None:
    registry = _registry(PaymentMode.LIVE)
    assert registry.effective_mode(PaymentMode.LIVE) is PaymentMode.LIVE
    assert registry.effective_mode(PaymentMode.DEMO) is PaymentMode.DEMO
    payme = registry.provider_for(PaymentMethod.PAYME, PaymentMode.LIVE)
    click = registry.provider_for(PaymentMethod.CLICK, PaymentMode.LIVE)
    assert {payme.name, click.name} == {"payme", "click"}
    assert registry.by_name("payme") is payme and registry.by_name("click") is click
    assert registry.by_name("demo").name == "demo"
    with pytest.raises(ValidationError):
        registry.by_name("paypal")
