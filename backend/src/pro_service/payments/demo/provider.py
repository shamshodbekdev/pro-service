from __future__ import annotations

import secrets

from pro_service.payments.base import PaymentIntent, PaymentRequest


class DemoPaymentProvider:
    """Stage-1 provider: no money moves.

    The pay URL opens the Mini App's demo payment page (clearly labelled TEST MODE).
    Confirming there calls the same ``CheckoutService.handle_payment_event`` that a real
    Payme/Click webhook will call.
    """

    name = "demo"
    is_test = True

    def __init__(self, public_base_url: str) -> None:
        self._base = public_base_url

    async def create_payment(self, request: PaymentRequest) -> PaymentIntent:
        external_id = f"demo-{request.method.value}-{secrets.token_urlsafe(12)}"
        return PaymentIntent(
            external_id=external_id,
            pay_url=f"{self._base}/pay/{external_id}",
            raw={"mode": "demo", "method": request.method.value},
        )

    async def refund(self, external_id: str, amount_tiyin: int) -> None:
        return None
