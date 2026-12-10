from __future__ import annotations

import pytest
from pydantic import SecretStr

from pro_service.core.config import PaymentMode, Settings
from pro_service.core.exceptions import ValidationError
from pro_service.domain.enums import PaymentMethod
from pro_service.payments.registry import PaymentRegistry


def _registry(mode: PaymentMode) -> PaymentRegistry:
    return PaymentRegistry(
        Settings(
            bot_token=SecretStr("1:x"),
            database_url=SecretStr("postgresql+asyncpg://u:p@127.0.0.1/db"),
            stock_encryption_key=SecretStr("k" * 44),
            payment_mode=mode,
            _env_file=None,  # type: ignore[call-arg]
        )
    )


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
