"""Payme (Paycom) provider: Stage 2.

TODO(stage-2):
* ``create_payment``: build the checkout URL
  ``https://checkout.paycom.uz/<base64("m=<merchant_id>;ac.order_id=<id>;a=<amount_tiyin>")>``
  (test host: ``checkout.test.paycom.uz``).
* Implement the Merchant API JSON-RPC endpoint in ``api/routers/webhooks.py``:
  CheckPerformTransaction, CreateTransaction, PerformTransaction, CancelTransaction,
  CheckTransaction, GetStatement, using Basic auth ``Paycom:<PAYME_SECRET_KEY>``.
* PerformTransaction → ``CheckoutService.handle_payment_event(PaymentEvent(...))``.
"""

from __future__ import annotations

from pro_service.core.config import Settings
from pro_service.payments.base import PaymentIntent, PaymentRequest


class PaymeProvider:
    name = "payme"
    is_test = False

    def __init__(self, settings: Settings) -> None:
        self.merchant_id = settings.payme_merchant_id
        self.secret_key = settings.payme_secret_key
        self.test = settings.payme_test

    async def create_payment(self, request: PaymentRequest) -> PaymentIntent:
        raise NotImplementedError("Payme integration is planned for Stage 2")

    async def refund(self, external_id: str, amount_tiyin: int) -> None:
        raise NotImplementedError("Payme integration is planned for Stage 2")
