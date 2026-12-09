from __future__ import annotations

from pro_service.core.config import PaymentMode, Settings
from pro_service.core.exceptions import ValidationError
from pro_service.domain.enums import PaymentMethod
from pro_service.payments.base import PaymentProvider
from pro_service.payments.click.provider import ClickProvider
from pro_service.payments.demo.provider import DemoPaymentProvider
from pro_service.payments.payme.provider import PaymeProvider


class PaymentRegistry:
    """Maps a payment method to its provider for the active payment mode.

    ``PAYMENT_MODE`` in the environment is the upper bound: in ``demo`` every method is
    served by the demo provider no matter what the admin settings say.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._demo = DemoPaymentProvider(settings.public_base_url)
        self._live: dict[PaymentMethod, PaymentProvider] = {
            PaymentMethod.PAYME: PaymeProvider(settings),
            PaymentMethod.CLICK: ClickProvider(settings),
        }

    def effective_mode(self, requested: PaymentMode) -> PaymentMode:
        if self._settings.payment_mode is PaymentMode.DEMO:
            return PaymentMode.DEMO
        return requested

    def provider_for(self, method: PaymentMethod, requested: PaymentMode) -> PaymentProvider:
        if self.effective_mode(requested) is PaymentMode.DEMO:
            return self._demo
        provider = self._live.get(method)
        if provider is None:  # pragma: no cover - enum is exhaustive
            raise ValidationError("payment_method_disabled")
        return provider

    def by_name(self, name: str) -> PaymentProvider:
        if name == self._demo.name:
            return self._demo
        for provider in self._live.values():
            if provider.name == name:
                return provider
        raise ValidationError("payment_method_disabled")
