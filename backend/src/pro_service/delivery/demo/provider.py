from __future__ import annotations

from pro_service.delivery.stock.provider import StockDeliveryProvider


class DemoDeliveryProvider(StockDeliveryProvider):
    """Stage-1 delivery: the real stock machinery with clearly fake seeded credentials.

    Identical to :class:`StockDeliveryProvider` except that deliveries are flagged as
    test mode, so the customer message carries a TEST MODE note.
    """

    test_mode = True
