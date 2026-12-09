"""Click provider: Stage 2.

TODO(stage-2):
* ``create_payment``: build
  ``https://my.click.uz/services/pay?service_id=..&merchant_id=..&amount=<so'm>&transaction_param=<order_id>``.
* Implement Prepare / Complete (SHOP API) callbacks in ``api/routers/webhooks.py`` with
  ``sign_string`` MD5 verification using ``CLICK_SECRET_KEY``.
* Complete → ``CheckoutService.handle_payment_event(PaymentEvent(...))``.
"""

from __future__ import annotations

from pro_service.core.config import Settings
from pro_service.payments.base import PaymentIntent, PaymentRequest


class ClickProvider:
    name = "click"
    is_test = False

    def __init__(self, settings: Settings) -> None:
        self.service_id = settings.click_service_id
        self.merchant_id = settings.click_merchant_id
        self.secret_key = settings.click_secret_key

    async def create_payment(self, request: PaymentRequest) -> PaymentIntent:
        raise NotImplementedError("Click integration is planned for Stage 2")

    async def refund(self, external_id: str, amount_tiyin: int) -> None:
        raise NotImplementedError("Click integration is planned for Stage 2")
