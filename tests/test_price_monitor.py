import tempfile
from dataclasses import replace
import unittest
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from database import Database
from price_monitor import record_offers_and_queue_alerts
from providers.base import Availability, DiscountKind, Product


class PriceMonitorTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = Database(str(Path(self.temp_dir.name) / "cenatica.db"))
        self.database.initialize()
        self.address = "Москва, Тверская, 10с1"
        self.database.add_verified_price_tracking(
            123, "Молоко 1 л", "perekrestok", "sku-1",
            self.address, Decimal("90.00")
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def product(self, *, price="89.90", availability=Availability.IN_STOCK):
        return Product(
            provider="perekrestok",
            external_id="sku-1",
            name="Молоко 1 л",
            price=Decimal(price),
            old_price=Decimal("99.90"),
            currency="RUB",
            availability=availability,
            address=self.address,
            observed_at=datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc),
            discount_kind=DiscountKind.SALE,
        )

    def test_offer_below_target_is_recorded_and_queued(self):
        count = record_offers_and_queue_alerts(self.database, [self.product()])
        self.assertEqual(count, 1)
        pending = self.database.get_pending_price_alerts(123)
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["price"], Decimal("89.90"))

    def test_offer_above_target_is_recorded_without_alert(self):
        count = record_offers_and_queue_alerts(
            self.database, [self.product(price="91.00")]
        )
        self.assertEqual(count, 0)
        self.assertEqual(self.database.get_pending_price_alerts(123), [])

    def test_out_of_stock_offer_does_not_alert(self):
        count = record_offers_and_queue_alerts(
            self.database,
            [self.product(availability=Availability.OUT_OF_STOCK)],
        )
        self.assertEqual(count, 0)

    def test_duplicate_snapshot_does_not_create_duplicate_alert(self):
        product = self.product()
        first = record_offers_and_queue_alerts(self.database, [product])
        second = record_offers_and_queue_alerts(self.database, [product])
        self.assertEqual(first, 1)
        self.assertEqual(second, 0)
        self.assertEqual(len(self.database.get_pending_price_alerts(123)), 1)

    def test_other_address_rule_is_not_triggered(self):
        product = replace(self.product(), address="Москва, Арбат, 5")
        count = record_offers_and_queue_alerts(self.database, [product])
        self.assertEqual(count, 0)


if __name__ == "__main__":
    unittest.main()
